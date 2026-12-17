"""Tests for FastAPI endpoints (/health, /graph, /benchmark, /select)."""

from __future__ import annotations

from pathlib import Path
import subprocess

from fastapi.testclient import TestClient

from impactlens.api import app
from impactlens.db import GraphDB
from impactlens.indexer import index_repo


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True)


def test_fastapi_endpoints(tmp_path: Path, monkeypatch) -> None:
    _git(tmp_path, "init")
    _git(tmp_path, "config", "user.email", "t@example.com")
    _git(tmp_path, "config", "user.name", "Test")

    (tmp_path / "calc.py").write_text("def inc(x: int) -> int:\n    return x + 1\n", encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_calc.py").write_text(
        "from calc import inc\n\ndef test_inc():\n    assert inc(1) == 2\n",
        encoding="utf-8",
    )
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-m", "init")

    (tmp_path / "calc.py").write_text("def inc(x: int) -> int:\n    return x + 2\n", encoding="utf-8")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-m", "update inc")

    with GraphDB(tmp_path) as db:
        index_repo(tmp_path, db=db)

    monkeypatch.setenv("IMPACTLENS_REPO", str(tmp_path))
    client = TestClient(app)

    r_health = client.get("/health")
    assert r_health.status_code == 200
    assert r_health.json()["indexed"] is True

    r_graph = client.get("/graph")
    assert r_graph.status_code == 200
    assert r_graph.json()["stats"]["symbols_total"] >= 4

    r_sel = client.get("/select", params={"base": "HEAD~1", "head": "HEAD"})
    assert r_sel.status_code == 200
    sel_data = r_sel.json()
    assert sel_data["selected_count"] == 1
    assert sel_data["selected_tests"][0]["test_id"] == "tests/test_calc.py::test_inc"

    r_bench = client.get("/benchmark")
    assert r_bench.status_code == 200
