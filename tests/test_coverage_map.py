"""Tests for dynamic coverage mapper and .coverage SQLite reader."""

from __future__ import annotations

from pathlib import Path

from impactlens.coverage_map import cov_index_repo, decode_numbits, ingest_coverage_db
from impactlens.db import GraphDB
from impactlens.indexer import index_repo


def test_decode_numbits() -> None:
    # Byte 0: bits 1 and 3 -> lines 1, 3; Byte 1: bit 2 -> line 10
    blob = bytes([0b00001010, 0b00000100])
    assert decode_numbits(blob) == {1, 3, 10}


def test_ingest_coverage_skips_gracefully_when_missing(tmp_path: Path) -> None:
    with GraphDB(tmp_path) as db:
        stats = ingest_coverage_db(tmp_path, db=db)
        assert stats.skipped is True
        assert stats.dynamic_edges_inserted == 0
        assert stats.reason is not None


def test_cov_index_creates_dynamic_cov_edges(tmp_path: Path) -> None:
    (tmp_path / "pkg.py").write_text(
        "def target_a(x: int) -> int:\n"
        "    return x + 1\n\n"
        "def target_b(x: int) -> int:\n"
        "    return x * 2\n",
        encoding="utf-8",
    )
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_pkg.py").write_text(
        "from pkg import target_a, target_b\n\n"
        "def test_only_a():\n"
        "    assert target_a(2) == 3\n\n"
        "def test_only_b():\n"
        "    assert target_b(3) == 6\n",
        encoding="utf-8",
    )

    with GraphDB(tmp_path) as db:
        index_repo(tmp_path, db=db)
        stats = cov_index_repo(tmp_path, db=db)
        assert stats.skipped is False
        assert stats.tests_mapped == 2
        assert stats.dynamic_edges_inserted >= 2

        dyn_edges = {
            (e.src_id, e.dst_id)
            for e in db.get_all_edges()
            if e.edge_type == "dynamic_cov" and e.source == "dynamic"
        }
        assert ("tests/test_pkg.py::test_only_a", "pkg.py::target_a") in dyn_edges
        assert ("tests/test_pkg.py::test_only_b", "pkg.py::target_b") in dyn_edges
        assert ("tests/test_pkg.py::test_only_a", "pkg.py::target_b") not in dyn_edges
