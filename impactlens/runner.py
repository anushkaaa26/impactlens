"""Pytest subset runner with JUnit XML parsing, isolation flake verifier, and history recording."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET

from impactlens.db import GraphDB
from impactlens.selector import SelectionReport


@dataclass
class TestExecutionRecord:
    """Outcome of a single test in the subset run (plus isolation re-check if failed)."""

    test_id: str
    pytest_nodeid: str
    status: str  # passed | failed | error | skipped | flaky_order_dependent
    duration_ms: float
    message: str = ""
    isolated_rerun_status: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class RunResult:
    """Complete result from running selected tests and verifying any failures in isolation."""

    base: str
    head: str
    head_sha: str
    selected_count: int
    executed_count: int
    passed_count: int
    failed_count: int
    flaky_count: int
    skipped_count: int
    wall_clock_ms: float
    returncode: int
    confirmed_failures: list[str] = field(default_factory=list)
    flaky_order_dependent: list[str] = field(default_factory=list)
    results: list[TestExecutionRecord] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return len(self.confirmed_failures) == 0 and self.returncode in (0, 5)

    def to_dict(self) -> dict:
        return {
            "base": self.base,
            "head": self.head,
            "head_sha": self.head_sha,
            "ok": self.ok,
            "selected_count": self.selected_count,
            "executed_count": self.executed_count,
            "passed_count": self.passed_count,
            "failed_count": self.failed_count,
            "flaky_count": self.flaky_count,
            "skipped_count": self.skipped_count,
            "wall_clock_ms": round(self.wall_clock_ms, 2),
            "returncode": self.returncode,
            "confirmed_failures": self.confirmed_failures,
            "flaky_order_dependent": self.flaky_order_dependent,
            "results": [r.to_dict() for r in self.results],
        }


def _resolve_head_sha(repo_root: Path, head: str) -> str:
    proc = subprocess.run(
        ["git", "rev-parse", "--short", head],
        cwd=repo_root,
        capture_output=True,
        text=True,
    )
    if proc.returncode == 0:
        return proc.stdout.strip()
    return head


def _build_junit_nodeid_map(test_ids: list[str]) -> dict[tuple[str, str], str]:
    """Map (junit_classname, test_func_name) candidates back to canonical test_ids."""
    mapping: dict[tuple[str, str], str] = {}
    for tid in test_ids:
        parts = tid.split("::")
        rel_file = parts[0]
        p = Path(rel_file)
        no_ext_parts = list(p.with_suffix("").parts)
        class_parts = parts[1:-1]
        func_name = parts[-1]

        candidates = [
            ".".join(no_ext_parts + class_parts),
            ".".join([p.stem] + class_parts),
        ]
        if len(no_ext_parts) > 1 and no_ext_parts[0] == "src":
            candidates.append(".".join(no_ext_parts[1:] + class_parts))

        for cls in candidates:
            mapping[(cls, func_name)] = tid
    return mapping


def _junit_to_nodeid(
    classname: str,
    name: str,
    nodeid_map: dict[tuple[str, str], str],
) -> tuple[str, str]:
    """Return (canonical_test_id, exact_pytest_nodeid_for_rerun)."""
    base_name = name.split("[", 1)[0]
    param_suffix = name[len(base_name) :]

    # Direct match
    if (classname, base_name) in nodeid_map:
        canon = nodeid_map[(classname, base_name)]
        return canon, f"{canon}{param_suffix}"

    # Suffix match on classname
    parts = classname.split(".")
    for start in range(1, len(parts)):
        sub_cls = ".".join(parts[start:])
        if (sub_cls, base_name) in nodeid_map:
            canon = nodeid_map[(sub_cls, base_name)]
            return canon, f"{canon}{param_suffix}"

    # Fallback synthesis from classname
    if classname:
        # Try treating classname as file + optional TestClass
        cls_tokens = classname.split(".")
        if cls_tokens and cls_tokens[-1].startswith("Test"):
            file_part = "/".join(cls_tokens[:-1]) + ".py"
            nodeid = f"{file_part}::{cls_tokens[-1]}::{name}"
            canon = f"{file_part}::{cls_tokens[-1]}::{base_name}"
        else:
            file_part = "/".join(cls_tokens) + ".py"
            nodeid = f"{file_part}::{name}"
            canon = f"{file_part}::{base_name}"
        return canon, nodeid

    return base_name, name


def parse_junit_xml(
    xml_path: Path,
    selected_test_ids: list[str],
) -> list[TestExecutionRecord]:
    """Parse pytest JUnit XML report into TestExecutionRecord list."""
    if not xml_path.is_file():
        return []
    tree = ET.parse(xml_path)
    root = tree.getroot()
    nodeid_map = _build_junit_nodeid_map(selected_test_ids)
    records: list[TestExecutionRecord] = []

    for tc in root.iter("testcase"):
        classname = tc.attrib.get("classname", "")
        name = tc.attrib.get("name", "")
        duration_ms = float(tc.attrib.get("time", "0") or 0.0) * 1000.0
        canon_id, rerun_nodeid = _junit_to_nodeid(classname, name, nodeid_map)

        failure_el = tc.find("failure")
        error_el = tc.find("error")
        skipped_el = tc.find("skipped")

        if failure_el is not None:
            status = "failed"
            msg = failure_el.attrib.get("message", "") or (failure_el.text or "")[:300]
        elif error_el is not None:
            status = "error"
            msg = error_el.attrib.get("message", "") or (error_el.text or "")[:300]
        elif skipped_el is not None:
            status = "skipped"
            msg = skipped_el.attrib.get("message", "")
        else:
            status = "passed"
            msg = ""

        records.append(
            TestExecutionRecord(
                test_id=canon_id,
                pytest_nodeid=rerun_nodeid,
                status=status,
                duration_ms=round(duration_ms, 3),
                message=msg.strip(),
            )
        )
    return records


def _run_isolated_test(
    repo_root: Path,
    nodeid: str,
    env: dict[str, str],
    timeout_s: float = 30.0,
) -> tuple[bool, float]:
    t0 = time.perf_counter()
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", nodeid, "-q", "--no-header", "--tb=short"],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout_s,
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return proc.returncode == 0, elapsed_ms


def run_selected_tests(
    repo_root: Path | str,
    selection: SelectionReport,
    db: GraphDB | None = None,
    verify_flakes: bool = True,
    record_history: bool = True,
    extra_pytest_args: list[str] | None = None,
) -> RunResult:
    """Execute selected tests + risk sample via pytest JUnit XML with isolation flake checking."""
    t0 = time.perf_counter()
    root = Path(repo_root).resolve()
    selected_ids = [t.test_id for t in selection.selected_tests]
    head_sha = _resolve_head_sha(root, selection.head)

    if not selected_ids:
        return RunResult(
            base=selection.base,
            head=selection.head,
            head_sha=head_sha,
            selected_count=0,
            executed_count=0,
            passed_count=0,
            failed_count=0,
            flaky_count=0,
            skipped_count=0,
            wall_clock_ms=0.0,
            returncode=0,
        )

    env = os.environ.copy()
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{root}{os.pathsep}{existing_pp}" if existing_pp else str(root)

    with tempfile.TemporaryDirectory() as tmpdir:
        xml_path = Path(tmpdir) / "junit.xml"
        cmd = [
            sys.executable,
            "-m",
            "pytest",
            *selected_ids,
            f"--junitxml={xml_path}",
            "-q",
            "--no-header",
            "--tb=short",
        ]
        if extra_pytest_args:
            cmd.extend(extra_pytest_args)

        proc = subprocess.run(cmd, cwd=root, env=env, capture_output=True, text=True)
        records = parse_junit_xml(xml_path, selected_ids)

    confirmed_failures: list[str] = []
    flaky_order_dependent: list[str] = []

    for rec in records:
        if rec.status in ("failed", "error"):
            if verify_flakes:
                passed_alone, _ = _run_isolated_test(root, rec.pytest_nodeid, env)
                if passed_alone:
                    rec.status = "flaky_order_dependent"
                    rec.isolated_rerun_status = "passed"
                    flaky_order_dependent.append(rec.test_id)
                else:
                    rec.isolated_rerun_status = "failed"
                    confirmed_failures.append(rec.test_id)
            else:
                confirmed_failures.append(rec.test_id)

    # Record back to DuckDB test_history
    if record_history and records:
        own_db = db is None
        graph_db = db or GraphDB(root)
        try:
            # Aggregate parametrized cases under canonical test_id
            agg: dict[str, tuple[str, float]] = {}
            for rec in records:
                prev = agg.get(rec.test_id)
                norm_status = "failed" if rec.status in ("failed", "error") else rec.status
                if prev is None:
                    agg[rec.test_id] = (norm_status, rec.duration_ms)
                else:
                    prev_status, prev_dur = prev
                    merged_status = "failed" if "failed" in (prev_status, norm_status) else norm_status
                    agg[rec.test_id] = (merged_status, prev_dur + rec.duration_ms)

            for tid, (status, dur_ms) in agg.items():
                graph_db.record_test_result(
                    test_id=tid,
                    status=status,
                    duration_ms=dur_ms,
                    run_sha=head_sha,
                )
        finally:
            if own_db:
                graph_db.close()

    wall_ms = (time.perf_counter() - t0) * 1000.0
    passed_count = sum(1 for r in records if r.status == "passed")
    failed_count = len(confirmed_failures)
    flaky_count = len(flaky_order_dependent)
    skipped_count = sum(1 for r in records if r.status == "skipped")

    effective_rc = proc.returncode
    if failed_count == 0 and flaky_count > 0 and proc.returncode == 1:
        effective_rc = 0

    return RunResult(
        base=selection.base,
        head=selection.head,
        head_sha=head_sha,
        selected_count=len(selected_ids),
        executed_count=len(records),
        passed_count=passed_count,
        failed_count=failed_count,
        flaky_count=flaky_count,
        skipped_count=skipped_count,
        wall_clock_ms=wall_ms,
        returncode=effective_rc,
        confirmed_failures=list(dict.fromkeys(confirmed_failures)),
        flaky_order_dependent=list(dict.fromkeys(flaky_order_dependent)),
        results=records,
    )
