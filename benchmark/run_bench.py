"""Historical commit-replay benchmark harness comparing 5 test selection strategies."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any

# Ensure repo root is importable when run directly as a script
_REPO_PARENT = Path(__file__).resolve().parent.parent
if str(_REPO_PARENT) not in sys.path:
    sys.path.insert(0, str(_REPO_PARENT))

from impactlens.coverage_map import cov_index_repo
from impactlens.db import GraphDB
from impactlens.diff import analyze_git_diff
from impactlens.indexer import index_repo, is_test_file
from impactlens.mutator import Mutant, apply_mutant_temporarily, generate_mutants_for_diff
from impactlens.runner import parse_junit_xml
from impactlens.selector import select_tests


def _run_pytest_subset(
    repo_root: Path,
    test_ids: list[str] | None,
    extra_args: list[str] | None = None,
    timeout_s: float = 120.0,
) -> tuple[int, float, list[str], set[str]]:
    """Run pytest (full or subset) and return (returncode, wall_ms, executed_ids, failed_ids)."""
    if test_ids is not None and len(test_ids) == 0:
        return 0, 0.0, [], set()

    env = os.environ.copy()
    pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{repo_root}{os.pathsep}{pp}" if pp else str(repo_root)

    with tempfile.TemporaryDirectory() as tmpdir:
        xml_path = Path(tmpdir) / "junit.xml"
        cmd = [sys.executable, "-m", "pytest"]
        if test_ids is not None:
            cmd.extend(test_ids)
        cmd.extend([f"--junitxml={xml_path}", "-q", "--no-header", "--tb=no"])
        if extra_args:
            cmd.extend(extra_args)

        t0 = time.perf_counter()
        proc = subprocess.run(
            cmd,
            cwd=repo_root,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout_s,
        )
        wall_ms = (time.perf_counter() - t0) * 1000.0
        records = parse_junit_xml(xml_path, test_ids or [])
        executed = list(dict.fromkeys(r.test_id for r in records))
        failed = {r.test_id for r in records if r.status in ("failed", "error")}
        return proc.returncode, wall_ms, executed, failed


def _evaluate_mutants(
    repo_root: Path,
    mutants: list[Mutant],
    test_ids: list[str] | None,
    timeout_s: float = 30.0,
) -> set[str]:
    """Return IDs of mutants killed (causing at least 1 test failure) by test_ids."""
    if not mutants:
        return set()
    if test_ids is not None and len(test_ids) == 0:
        return set()

    env = os.environ.copy()
    pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{repo_root}{os.pathsep}{pp}" if pp else str(repo_root)

    killed: set[str] = set()
    for m in mutants:
        cmd = [sys.executable, "-m", "pytest"]
        if test_ids is not None:
            cmd.extend(test_ids)
        cmd.extend(["-x", "-q", "--no-header", "--tb=no"])
        try:
            with apply_mutant_temporarily(repo_root, m):
                proc = subprocess.run(
                    cmd,
                    cwd=repo_root,
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=timeout_s,
                )
            if proc.returncode != 0:
                killed.add(m.id)
        except subprocess.TimeoutExpired:
            killed.add(m.id)
    return killed


def _same_file_heuristic_tests(
    changed_files: list[str],
    all_test_ids: list[str],
) -> list[str]:
    changed_stems: set[str] = set()
    changed_test_files: set[str] = set()
    for f in changed_files:
        if not f.endswith(".py"):
            continue
        p = Path(f)
        if is_test_file(f):
            changed_test_files.add(f)
        else:
            changed_stems.add(p.stem)

    selected: list[str] = []
    for tid in all_test_ids:
        tfile = tid.split("::", 1)[0]
        tstem = Path(tfile).stem
        if tfile in changed_test_files:
            selected.append(tid)
            continue
        for stem in changed_stems:
            if tstem == f"test_{stem}" or tstem == f"{stem}_test" or tstem == stem:
                selected.append(tid)
                break
    return sorted(dict.fromkeys(selected))


def _git_checkout(repo_dir: Path, ref: str) -> None:
    subprocess.run(
        ["git", "checkout", "--force", ref],
        cwd=repo_dir,
        check=True,
        capture_output=True,
        text=True,
    )
    subprocess.run(
        ["git", "clean", "-fd", "-e", ".impactlens", "-e", ".testmondata", "-e", ".coverage"],
        cwd=repo_dir,
        check=True,
        capture_output=True,
        text=True,
    )


def run_benchmark(
    repo_path: Path | str = ".",
    commits: int = 20,
    out_path: Path | str | None = None,
) -> dict[str, Any]:
    """Replay up to N commit pairs in an isolated clone and benchmark all 5 strategies."""
    src_repo = Path(repo_path).resolve()
    repo_name = src_repo.name

    log_proc = subprocess.run(
        ["git", "log", f"-n{commits + 1}", "--reverse", "--format=%H"],
        cwd=src_repo,
        capture_output=True,
        text=True,
    )
    if log_proc.returncode != 0:
        raise RuntimeError(f"Failed to read git log from {src_repo}: {log_proc.stderr}")
    shas = [line.strip() for line in log_proc.stdout.splitlines() if line.strip()]
    if len(shas) < 2:
        raise RuntimeError(
            f"Need at least 2 commits in {src_repo} to replay commit pairs (found {len(shas)})."
        )

    pairs = [(shas[i], shas[i + 1]) for i in range(len(shas) - 1)]

    strategy_names = [
        "Full Suite",
        "Same-file Heuristic",
        "pytest-testmon",
        "ImpactLens (Static Only)",
        "ImpactLens (Hybrid + Risk Sample)",
    ]
    accum: dict[str, list[dict[str, float]]] = {name: [] for name in strategy_names}
    commit_reports: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory() as tmpdir:
        work_repo = Path(tmpdir) / repo_name
        subprocess.run(
            ["git", "clone", "--no-hardlinks", str(src_repo), str(work_repo)],
            check=True,
            capture_output=True,
            text=True,
        )

        # Prime base commit for incremental testmon & ImpactLens index
        first_base = pairs[0][0]
        _git_checkout(work_repo, first_base)
        with GraphDB(work_repo) as db:
            index_repo(work_repo, db=db)
            cov_index_repo(work_repo, db=db)
        _run_pytest_subset(work_repo, None, extra_args=["--testmon"])

        for base_sha, head_sha in pairs:
            _git_checkout(work_repo, head_sha)
            diff = analyze_git_diff(work_repo, base=base_sha, head=head_sha)
            if not any(f.endswith(".py") for f in diff.changed_files):
                continue

            # 1. Full Suite baseline
            full_rc, full_ms, full_executed, _ = _run_pytest_subset(work_repo, None)
            with GraphDB(work_repo) as db:
                t_idx0 = time.perf_counter()
                index_repo(work_repo, db=db)
                static_idx_ms = (time.perf_counter() - t_idx0) * 1000.0
                all_tests = [t.id for t in db.get_all_tests()]

                total_tests = max(len(all_tests), len(full_executed), 1)

                # Generate diff-scoped mutants on head
                mutants = generate_mutants_for_diff(
                    work_repo, base=base_sha, head=head_sha, max_mutants=8, diff_analysis=diff
                )
                full_killed = _evaluate_mutants(work_repo, mutants, None)
                denom_mutants = len(full_killed)

                def _recall(killed: set[str]) -> float:
                    if denom_mutants == 0:
                        return 100.0
                    return round(len(killed & full_killed) / denom_mutants * 100.0, 2)

                def _saved(runtime_ms: float) -> float:
                    if full_ms <= 0:
                        return 0.0
                    return round(max(0.0, (full_ms - runtime_ms) / full_ms * 100.0), 2)

                # Record Full Suite
                accum["Full Suite"].append(
                    {
                        "tests_selected_pct": 100.0,
                        "mutant_recall_pct": 100.0,
                        "wall_clock_saved_pct": 0.0,
                        "indexing_overhead_ms": 0.0,
                        "runtime_ms": full_ms,
                    }
                )

                # 2. Same-file Heuristic
                sf_tests = _same_file_heuristic_tests(diff.changed_files, all_tests)
                _, sf_ms, _, _ = _run_pytest_subset(work_repo, sf_tests)
                sf_killed = _evaluate_mutants(work_repo, mutants, sf_tests)
                accum["Same-file Heuristic"].append(
                    {
                        "tests_selected_pct": round(len(sf_tests) / total_tests * 100.0, 2),
                        "mutant_recall_pct": _recall(sf_killed),
                        "wall_clock_saved_pct": _saved(sf_ms),
                        "indexing_overhead_ms": 0.0,
                        "runtime_ms": sf_ms,
                    }
                )

                # 3. pytest-testmon
                t_tm0 = time.perf_counter()
                tm_rc, tm_ms, tm_executed, _ = _run_pytest_subset(
                    work_repo, None, extra_args=["--testmon"]
                )
                tm_killed = _evaluate_mutants(
                    work_repo, mutants, tm_executed if tm_executed else None
                ) if tm_executed else set()
                if tm_rc not in (0, 5) and not tm_executed:
                    tm_pct = 0.0
                    tm_recall = 0.0
                else:
                    tm_pct = round(min(100.0, len(tm_executed) / total_tests * 100.0), 2)
                    tm_recall = _recall(tm_killed)
                accum["pytest-testmon"].append(
                    {
                        "tests_selected_pct": tm_pct,
                        "mutant_recall_pct": tm_recall,
                        "wall_clock_saved_pct": _saved(tm_ms),
                        "indexing_overhead_ms": 0.0,
                        "runtime_ms": tm_ms,
                    }
                )

                # 4. ImpactLens (Static Only)
                static_sel = select_tests(
                    work_repo,
                    base=base_sha,
                    head=head_sha,
                    db=db,
                    diff_analysis=diff,
                    use_dynamic=False,
                    include_risk_sample=False,
                )
                static_ids = [t.test_id for t in static_sel.selected_tests]
                _, st_ms, _, _ = _run_pytest_subset(work_repo, static_ids)
                st_killed = _evaluate_mutants(work_repo, mutants, static_ids)
                accum["ImpactLens (Static Only)"].append(
                    {
                        "tests_selected_pct": round(len(static_ids) / total_tests * 100.0, 2),
                        "mutant_recall_pct": _recall(st_killed),
                        "wall_clock_saved_pct": _saved(st_ms),
                        "indexing_overhead_ms": round(static_idx_ms, 2),
                        "runtime_ms": st_ms,
                    }
                )

                # 5. ImpactLens (Hybrid + Risk Sample)
                hyb_sel = select_tests(
                    work_repo,
                    base=base_sha,
                    head=head_sha,
                    db=db,
                    diff_analysis=diff,
                    use_dynamic=True,
                    include_risk_sample=True,
                )
                hyb_ids = [t.test_id for t in hyb_sel.selected_tests]
                _, hyb_ms, _, _ = _run_pytest_subset(work_repo, hyb_ids)
                hyb_killed = _evaluate_mutants(work_repo, mutants, hyb_ids)

                # Refresh coverage map after head run to track ongoing dynamic indexing overhead
                cov_stats = cov_index_repo(work_repo, db=db)
                accum["ImpactLens (Hybrid + Risk Sample)"].append(
                    {
                        "tests_selected_pct": round(len(hyb_ids) / total_tests * 100.0, 2),
                        "mutant_recall_pct": _recall(hyb_killed),
                        "wall_clock_saved_pct": _saved(hyb_ms),
                        "indexing_overhead_ms": round(static_idx_ms + cov_stats.duration_ms, 2),
                        "runtime_ms": hyb_ms,
                    }
                )

                commit_reports.append(
                    {
                        "base": base_sha[:8],
                        "head": head_sha[:8],
                        "total_tests": total_tests,
                        "mutants_generated": len(mutants),
                        "full_killed_mutants": denom_mutants,
                        "fallback_full_suite": diff.fallback_full_suite,
                        "full_runtime_ms": round(full_ms, 2),
                        "same_file_selected": len(sf_tests),
                        "testmon_selected": len(tm_executed),
                        "impactlens_static_selected": len(static_ids),
                        "impactlens_hybrid_selected": len(hyb_ids),
                    }
                )

    strategies_summary: list[dict[str, Any]] = []
    for name in strategy_names:
        rows = accum[name]
        n = max(len(rows), 1)
        strategies_summary.append(
            {
                "strategy": name,
                "tests_selected_pct": round(sum(r["tests_selected_pct"] for r in rows) / n, 2),
                "mutant_recall_pct": round(sum(r["mutant_recall_pct"] for r in rows) / n, 2),
                "wall_clock_saved_pct": round(sum(r["wall_clock_saved_pct"] for r in rows) / n, 2),
                "indexing_overhead_ms": round(sum(r["indexing_overhead_ms"] for r in rows) / n, 2),
                "avg_runtime_ms": round(sum(r["runtime_ms"] for r in rows) / n, 2),
            }
        )

    result = {
        "is_sample": False,
        "repo_name": repo_name,
        "repo_path": str(src_repo),
        "commits_evaluated": len(commit_reports),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "strategies": strategies_summary,
        "commits": commit_reports,
    }

    if out_path is not None:
        out_file = Path(out_path)
        out_file.parent.mkdir(parents=True, exist_ok=True)
        out_file.write_text(json.dumps(result, indent=2), encoding="utf-8")

    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="ImpactLens commit-replay benchmark harness")
    parser.add_argument("--repo", default=".", help="Path to target git repository")
    parser.add_argument("--commits", type=int, default=20, help="Max historical commits to replay")
    parser.add_argument(
        "--out",
        default="benchmark/results/impactlens_bench.json",
        help="Output JSON tearsheet path",
    )
    args = parser.parse_args()
    res = run_benchmark(repo_path=args.repo, commits=args.commits, out_path=args.out)
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
