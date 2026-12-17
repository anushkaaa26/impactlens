"""Tests for GraphDB and static AST indexer with SHA-256 caching."""

from __future__ import annotations

from pathlib import Path

from impactlens.db import GraphDB
from impactlens.indexer import index_repo


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def test_indexer_sha256_caching_and_pruning(tmp_path: Path) -> None:
    _write(
        tmp_path / "app" / "__init__.py",
        "",
    )
    _write(
        tmp_path / "app" / "parser.py",
        "def parse(raw: str) -> dict:\n    return {'v': raw.strip()}\n",
    )
    _write(
        tmp_path / "app" / "config.py",
        "from app.parser import parse\n\ndef load_config(raw: str) -> dict:\n    return parse(raw)\n",
    )
    _write(
        tmp_path / "tests" / "test_cli.py",
        "from app.config import load_config\n\ndef test_cli_load():\n    assert load_config('ok') == {'v': 'ok'}\n",
    )

    with GraphDB(tmp_path) as db:
        first = index_repo(tmp_path, db=db)
        assert first.files_total == 4
        assert first.files_indexed == 4
        assert first.files_skipped_cached == 0

        # Second index run with no changes must skip all cached files
        second = index_repo(tmp_path, db=db)
        assert second.files_indexed == 0
        assert second.files_skipped_cached == 4

        # Modify only parser.py -> re-index only 1 file
        _write(
            tmp_path / "app" / "parser.py",
            "def parse(raw: str) -> dict:\n    return {'v': raw.upper()}\n",
        )
        third = index_repo(tmp_path, db=db)
        assert third.files_indexed == 1
        assert third.files_skipped_cached == 3

        # Delete config.py -> pruned cleanly
        (tmp_path / "app" / "config.py").unlink()
        fourth = index_repo(tmp_path, db=db)
        assert fourth.files_pruned == 1
        assert db.get_symbol("app/config.py::load_config") is None


def test_indexer_extracts_calls_inheritance_fixtures_and_wildcards(tmp_path: Path) -> None:
    _write(
        tmp_path / "core.py",
        (
            "class BaseRunner:\n"
            "    def execute(self) -> int:\n"
            "        return 1\n\n"
            "class FastRunner(BaseRunner):\n"
            "    def run_all(self, handler) -> int:\n"
            "        return handler.dynamic_step() + self.execute()\n"
        ),
    )
    _write(
        tmp_path / "tests" / "conftest.py",
        "import pytest\n\n@pytest.fixture\ndef runner_ctx():\n    return {'ready': True}\n",
    )
    _write(
        tmp_path / "tests" / "test_runner.py",
        (
            "from core import FastRunner\n\n"
            "def test_fast_runner(runner_ctx):\n"
            "    r = FastRunner()\n"
            "    assert runner_ctx['ready'] and r.execute() == 1\n"
        ),
    )

    with GraphDB(tmp_path) as db:
        index_repo(tmp_path, db=db)
        edges = {(e.src_id, e.dst_id, e.edge_type) for e in db.get_all_edges()}

        assert ("core.py::FastRunner", "core.py::BaseRunner", "inherit") in edges
        assert ("core.py::FastRunner::run_all", "*::dynamic_step", "call") in edges
        assert ("core.py::FastRunner::run_all", "core.py::BaseRunner::execute", "call") in edges
        assert ("tests/test_runner.py::test_fast_runner", "tests/conftest.py::runner_ctx", "fixture") in edges
        assert ("tests/test_runner.py::test_fast_runner", "core.py::FastRunner::execute", "call") in edges
