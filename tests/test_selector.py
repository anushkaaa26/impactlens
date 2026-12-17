"""Tests for hybrid reverse-BFS test selector, shortest paths, depth broadening, and risk sampling."""

from __future__ import annotations

from pathlib import Path
import subprocess

from impactlens.db import EdgeRecord, GraphDB, SymbolRecord
from impactlens.diff import DiffAnalysis, SymbolChange
from impactlens.indexer import index_repo
from impactlens.selector import select_tests


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True)


def test_selector_reverse_bfs_shortest_path_and_signature_broadening(tmp_path: Path) -> None:
    _git(tmp_path, "init")
    _git(tmp_path, "config", "user.email", "t@example.com")
    _git(tmp_path, "config", "user.name", "Test")

    (tmp_path / "parser.py").write_text(
        "def parse(txt: str) -> str:\n    return txt.strip()\n",
        encoding="utf-8",
    )
    (tmp_path / "config.py").write_text(
        "from parser import parse\n\ndef load_config(txt: str) -> str:\n    return parse(txt)\n",
        encoding="utf-8",
    )
    (tmp_path / "service.py").write_text(
        "from config import load_config\n\ndef boot(txt: str) -> str:\n    return load_config(txt)\n",
        encoding="utf-8",
    )
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_cli.py").write_text(
        "from config import load_config\nfrom service import boot\n\n"
        "def test_cli_load():\n"
        "    assert load_config(' a ') == 'a'\n\n"
        "def test_deep_boot():\n"
        "    assert boot(' a ') == 'a'\n\n"
        "def test_unrelated():\n"
        "    assert 1 + 1 == 2\n",
        encoding="utf-8",
    )
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-m", "init")

    # Commit 2: body_only on parse()
    (tmp_path / "parser.py").write_text(
        "def parse(txt: str) -> str:\n    return txt.strip().lower()\n",
        encoding="utf-8",
    )
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-m", "body change")

    with GraphDB(tmp_path) as db:
        index_repo(tmp_path, db=db)

        # body_only uses depth 2 -> reaches test_cli_load (distance 2), stops before 3-hop test_deep_boot
        rep_body = select_tests(
            tmp_path,
            base="HEAD~1",
            head="HEAD",
            db=db,
            include_risk_sample=False,
        )
        assert rep_body.bfs_depth_used == 2
        by_id = {t.test_id: t for t in rep_body.selected_tests}
        assert "tests/test_cli.py::test_cli_load" in by_id
        assert by_id["tests/test_cli.py::test_cli_load"].shortest_path == "parse() ← load_config() ← test_cli_load"
        assert by_id["tests/test_cli.py::test_cli_load"].distance == 2
        assert by_id["tests/test_cli.py::test_cli_load"].selection_reason == "static_fallback"
        assert "tests/test_cli.py::test_deep_boot" not in by_id

        # Now add a dynamic_cov edge from test_unrelated -> parse() and test ranking + dynamic preference
        db.upsert_edges(
            [
                EdgeRecord(
                    src_id="tests/test_cli.py::test_unrelated",
                    dst_id="parser.py::parse",
                    edge_type="dynamic_cov",
                    source="dynamic",
                )
            ]
        )
        rep_dyn = select_tests(
            tmp_path,
            base="HEAD~1",
            head="HEAD",
            db=db,
            include_risk_sample=False,
        )
        assert rep_dyn.selected_tests[0].test_id == "tests/test_cli.py::test_unrelated"
        assert rep_dyn.selected_tests[0].selection_reason == "dynamic_cov"
        assert rep_dyn.selected_tests[0].distance == 1

    # Commit 3: signature_change on parse() -> broadens static BFS depth to 4, reaching test_deep_boot (distance 3)
    (tmp_path / "parser.py").write_text(
        "def parse(txt: str, upper: bool = False) -> str:\n    return txt.strip()\n",
        encoding="utf-8",
    )
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-m", "signature change")
    with GraphDB(tmp_path) as db:
        index_repo(tmp_path, db=db)
        rep_sig = select_tests(
            tmp_path,
            base="HEAD~1",
            head="HEAD",
            db=db,
            include_risk_sample=False,
        )
        assert rep_sig.has_signature_change is True
        assert rep_sig.bfs_depth_used >= 3
        sig_ids = {t.test_id for t in rep_sig.selected_tests}
        assert "tests/test_cli.py::test_cli_load" in sig_ids
        assert "tests/test_cli.py::test_deep_boot" in sig_ids


def test_selector_risk_weighted_sampling_and_ranking(tmp_path: Path) -> None:
    with GraphDB(tmp_path) as db:
        # 50 tests: test_00..test_49 -> 5% of 49 = 2, so max(15, 2) = 15 sampled
        syms = [
            SymbolRecord("app.py::fn", "app.py", "fn", "function", 1, 3, "h0"),
            SymbolRecord("tests/conftest.py::shared_fx", "tests/conftest.py", "shared_fx", "function", 1, 3, "hf"),
        ]
        edges: list[EdgeRecord] = [
            EdgeRecord("tests/test_suite.py::test_00", "app.py::fn", "call", "static"),
        ]
        for i in range(50):
            tid = f"tests/test_suite.py::test_{i:02d}"
            syms.append(SymbolRecord(tid, "tests/test_suite.py", f"test_{i:02d}", "test", 10 + i, 12 + i, f"ht{i}"))
            if i in (25, 30, 42):
                edges.append(EdgeRecord(tid, "tests/conftest.py::shared_fx", "fixture", "static"))

        db.replace_file_static_data("app.py", "sha_app", syms[:1], [])
        db.replace_file_static_data("tests/conftest.py", "sha_cf", syms[1:2], [])
        db.replace_file_static_data("tests/test_suite.py", "sha_ts", syms[2:], edges)

        # Give test_37 high fail_count so it is prioritized in risk sample
        db.record_test_result("tests/test_suite.py::test_37", "failed", 15.0, "abc")
        db.record_test_result("tests/test_suite.py::test_37", "failed", 15.0, "abd")

        diff = DiffAnalysis(
            base="HEAD~1",
            head="HEAD",
            changed_files=["app.py"],
            changes=[SymbolChange("app.py::fn", "app.py", "fn", "function", "body_only", (2,))],
        )
        rep1 = select_tests(tmp_path, base="HEAD~1", head="HEAD", db=db, diff_analysis=diff)
        rep2 = select_tests(tmp_path, base="HEAD~1", head="HEAD", db=db, diff_analysis=diff)

        # Deterministic across runs
        assert [t.test_id for t in rep1.selected_tests] == [t.test_id for t in rep2.selected_tests]

        risk_items = [t for t in rep1.selected_tests if t.selection_reason == "risk_sample"]
        assert len(risk_items) == 15  # max(15, int(0.05 * 49))
        risk_ids = {t.test_id for t in risk_items}
        assert "tests/test_suite.py::test_37" in risk_ids
        assert "tests/test_suite.py::test_25" in risk_ids
