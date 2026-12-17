"""Dynamic per-test coverage collector and .coverage SQLite edge mapper."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
from typing import Optional

from impactlens.db import EdgeRecord, GraphDB, SymbolRecord


@dataclass
class CoverageMapStats:
    """Summary from dynamic coverage collection and ingestion."""

    skipped: bool
    reason: str | None
    tests_mapped: int
    dynamic_edges_inserted: int
    pytest_returncode: int | None
    duration_ms: float

    def to_dict(self) -> dict:
        return asdict(self)


def decode_numbits(numbits: bytes) -> set[int]:
    """Decode coverage.py line_bits BLOB into executed 1-based line numbers."""
    lines: set[int] = set()
    for byte_i, byte in enumerate(numbits):
        if byte == 0:
            continue
        for bit_i in range(8):
            if byte & (1 << bit_i):
                lines.add(byte_i * 8 + bit_i)
    return lines


def _build_test_context_lookup(tests: list[SymbolRecord]) -> dict[str, str]:
    """Build lookup mapping coverage dynamic_context strings to test SymbolRecord IDs."""
    lookup: dict[str, str] = {}
    ambiguous: set[str] = set()

    def _register(key: str, test_id: str) -> None:
        if not key or key in ambiguous:
            return
        if key in lookup and lookup[key] != test_id:
            del lookup[key]
            ambiguous.add(key)
        else:
            lookup[key] = test_id

    for t in tests:
        # Canonical nodeid e.g. tests/test_diff.py::TestFoo::test_bar
        lookup[t.id] = t.id
        parts = t.id.split("::")
        rel_file = parts[0]
        qual_parts = parts[1:]

        p = Path(rel_file)
        no_ext_parts = list(p.with_suffix("").parts)
        dotted_full = ".".join(no_ext_parts + qual_parts)
        dotted_stem = ".".join([p.stem] + qual_parts)

        _register(dotted_full, t.id)
        _register(dotted_stem, t.id)
        if len(no_ext_parts) > 1 and no_ext_parts[0] == "src":
            _register(".".join(no_ext_parts[1:] + qual_parts), t.id)
        _register(t.name, t.id)

    return lookup


def _resolve_context_to_test_id(
    raw_context: str,
    lookup: dict[str, str],
) -> str | None:
    if not raw_context:
        return None
    # Strip pytest phase suffix such as "|run", "|setup", "|teardown"
    ctx = raw_context.split("|", 1)[0].strip()
    if not ctx:
        return None
    # Strip parametrize suffix "[...]" if present
    base_ctx = ctx.split("[", 1)[0].strip()

    for candidate in (ctx, base_ctx):
        if candidate in lookup:
            return lookup[candidate]
    # Suffix fallback for nested package roots
    for candidate in (ctx, base_ctx):
        parts = candidate.split(".")
        for start in range(1, len(parts)):
            sub = ".".join(parts[start:])
            if sub in lookup:
                return lookup[sub]
    return None


def _normalize_cov_path(repo_root: Path, raw_path: str) -> str | None:
    p = Path(raw_path)
    try:
        resolved = p.resolve() if p.is_absolute() else (repo_root / p).resolve()
        return resolved.relative_to(repo_root).as_posix()
    except ValueError:
        return None


def _matching_symbols_for_lines(
    symbols: list[SymbolRecord],
    covered_lines: set[int],
) -> list[SymbolRecord]:
    """Map covered line numbers onto narrowest overlapping symbols in a file."""
    if not symbols or not covered_lines:
        return []
    non_module = [s for s in symbols if s.kind != "module"]
    matched_ids: set[str] = set()
    matched: list[SymbolRecord] = []

    for ln in covered_lines:
        # Find narrowest function/test/class enclosing this line
        enclosing = [s for s in non_module if s.start_line <= ln <= s.end_line]
        if enclosing:
            enclosing.sort(
                key=lambda s: (
                    0 if s.kind in ("function", "test") else 1,
                    s.end_line - s.start_line,
                )
            )
            chosen = enclosing[0]
            if chosen.id not in matched_ids:
                matched_ids.add(chosen.id)
                matched.append(chosen)

    if not matched:
        for s in symbols:
            if s.kind == "module" and s.id not in matched_ids:
                matched_ids.add(s.id)
                matched.append(s)

    return matched


def run_coverage_collection(
    repo_root: Path | str = ".",
    cov_file: Path | None = None,
    pytest_args: list[str] | None = None,
) -> tuple[int, Path]:
    """Execute pytest under coverage.py with dynamic_context = test_function."""
    root = Path(repo_root).resolve()
    data_file = cov_file or (root / ".coverage")
    rc_dir = root / ".impactlens"
    rc_dir.mkdir(parents=True, exist_ok=True)
    rc_path = rc_dir / ".coveragerc"
    rc_path.write_text(
        "\n".join(
            [
                "[run]",
                "branch = False",
                "dynamic_context = test_function",
                f"source = {root}",
                "omit =",
                "    */.venv/*",
                "    */venv/*",
                "    */site-packages/*",
                "    */.impactlens/*",
                "",
            ]
        ),
        encoding="utf-8",
    )

    env = os.environ.copy()
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = (
        f"{root}{os.pathsep}{existing_pp}" if existing_pp else str(root)
    )
    env["COVERAGE_FILE"] = str(data_file)

    cmd = [
        sys.executable,
        "-m",
        "coverage",
        "run",
        f"--rcfile={rc_path}",
        "-m",
        "pytest",
        "-q",
        "--no-header",
    ]
    if pytest_args:
        cmd.extend(pytest_args)

    proc = subprocess.run(cmd, cwd=root, env=env, capture_output=True, text=True)
    return proc.returncode, data_file


def ingest_coverage_db(
    repo_root: Path | str = ".",
    db: GraphDB | None = None,
    cov_file: Path | str | None = None,
    pytest_returncode: int | None = None,
) -> CoverageMapStats:
    """Read .coverage SQLite DB and insert dynamic_cov edges into GraphDB."""
    t0 = time.perf_counter()
    root = Path(repo_root).resolve()
    data_file = Path(cov_file).resolve() if cov_file else (root / ".coverage")

    if not data_file.is_file():
        return CoverageMapStats(
            skipped=True,
            reason=f"Coverage database not found at {data_file}; skipping dynamic mapping.",
            tests_mapped=0,
            dynamic_edges_inserted=0,
            pytest_returncode=pytest_returncode,
            duration_ms=(time.perf_counter() - t0) * 1000.0,
        )

    own_db = db is None
    graph_db = db or GraphDB(root)
    try:
        all_symbols = graph_db.get_symbols()
        tests = [s for s in all_symbols if s.kind == "test"]
        context_lookup = _build_test_context_lookup(tests)

        symbols_by_file: dict[str, list[SymbolRecord]] = {}
        for sym in all_symbols:
            symbols_by_file.setdefault(sym.file, []).append(sym)

        edges: list[EdgeRecord] = []
        mapped_tests: set[str] = set()

        conn = sqlite3.connect(str(data_file))
        try:
            tables = {
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            if not {"context", "file", "line_bits"}.issubset(tables):
                return CoverageMapStats(
                    skipped=True,
                    reason=".coverage SQLite database does not contain context/file/line_bits tables.",
                    tests_mapped=0,
                    dynamic_edges_inserted=0,
                    pytest_returncode=pytest_returncode,
                    duration_ms=(time.perf_counter() - t0) * 1000.0,
                )

            rows = conn.execute(
                """
                SELECT c.context, f.path, lb.numbits
                FROM line_bits lb
                JOIN context c ON lb.context_id = c.id
                JOIN file f ON lb.file_id = f.id
                WHERE c.context != ''
                """
            ).fetchall()
        finally:
            conn.close()

        for raw_ctx, raw_path, numbits in rows:
            test_id = _resolve_context_to_test_id(raw_ctx, context_lookup)
            if test_id is None:
                continue
            rel_path = _normalize_cov_path(root, raw_path)
            if rel_path is None:
                continue
            file_syms = symbols_by_file.get(rel_path)
            if not file_syms:
                continue
            covered_lines = decode_numbits(numbits)
            hit_syms = _matching_symbols_for_lines(file_syms, covered_lines)
            for sym in hit_syms:
                if sym.id == test_id:
                    continue
                mapped_tests.add(test_id)
                edges.append(
                    EdgeRecord(
                        src_id=test_id,
                        dst_id=sym.id,
                        edge_type="dynamic_cov",
                        source="dynamic",
                    )
                )

        inserted = graph_db.replace_dynamic_cov_edges(edges)
        return CoverageMapStats(
            skipped=False,
            reason=None,
            tests_mapped=len(mapped_tests),
            dynamic_edges_inserted=inserted,
            pytest_returncode=pytest_returncode,
            duration_ms=(time.perf_counter() - t0) * 1000.0,
        )
    finally:
        if own_db:
            graph_db.close()


def cov_index_repo(
    repo_root: Path | str = ".",
    db: GraphDB | None = None,
    pytest_args: list[str] | None = None,
) -> CoverageMapStats:
    """Run pytest with dynamic_context coverage and store dynamic_cov edges."""
    root = Path(repo_root).resolve()
    rc, data_file = run_coverage_collection(root, pytest_args=pytest_args)
    return ingest_coverage_db(
        repo_root=root,
        db=db,
        cov_file=data_file,
        pytest_returncode=rc,
    )
