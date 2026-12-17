"""Tests for isolation flake-verifying runner and mutation-gated test generator."""

from __future__ import annotations

from pathlib import Path

from impactlens.db import GraphDB
from impactlens.diff import DiffAnalysis, SymbolChange
from impactlens.generator import evaluate_drafted_test_gate, generate_and_verify_tests
from impactlens.indexer import index_repo
from impactlens.runner import run_selected_tests
from impactlens.selector import SelectedTest, SelectionReport


def test_runner_isolation_flake_verifier_and_history_recording(tmp_path: Path) -> None:
    (tmp_path / "state.py").write_text("FLAG = False\n", encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_order.py").write_text(
        "import state\n\n"
        "def test_1_pollutes_state():\n"
        "    state.FLAG = True\n"
        "    assert state.FLAG\n\n"
        "def test_2_fails_when_polluted():\n"
        "    assert state.FLAG is False\n\n"
        "def test_3_real_failure():\n"
        "    assert 1 == 2\n",
        encoding="utf-8",
    )

    with GraphDB(tmp_path) as db:
        index_repo(tmp_path, db=db)
        sel = SelectionReport(
            base="HEAD~1",
            head="HEAD",
            total_tests=3,
            selected_count=3,
            skipped_count=0,
            selection_pct=100.0,
            fallback_full_suite=False,
            fallback_reason=None,
            has_signature_change=False,
            bfs_depth_used=2,
            changed_symbols=[],
            selected_tests=[
                SelectedTest("tests/test_order.py::test_1_pollutes_state", "static_fallback", "test_1", 0),
                SelectedTest("tests/test_order.py::test_2_fails_when_polluted", "static_fallback", "test_2", 0),
                SelectedTest("tests/test_order.py::test_3_real_failure", "static_fallback", "test_3", 0),
            ],
            skipped_tests=[],
            graph_nodes=[],
            graph_edges=[],
        )
        res = run_selected_tests(tmp_path, sel, db=db, verify_flakes=True)

        assert res.flaky_order_dependent == ["tests/test_order.py::test_2_fails_when_polluted"]
        assert res.confirmed_failures == ["tests/test_order.py::test_3_real_failure"]
        assert not res.ok

        history = db.get_test_history()
        assert history["tests/test_order.py::test_1_pollutes_state"].last_status == "passed"
        assert history["tests/test_order.py::test_2_fails_when_polluted"].last_status == "flaky_order_dependent"
        assert history["tests/test_order.py::test_3_real_failure"].fail_count == 1


def test_generator_deterministic_gate_accepts_and_rejects(tmp_path: Path) -> None:
    (tmp_path / "math_ops.py").write_text(
        "def discount_price(price: int, vip: bool) -> int:\n"
        "    if price >= 100 and vip:\n"
        "        return price - 20\n"
        "    return price\n",
        encoding="utf-8",
    )

    with GraphDB(tmp_path) as db:
        index_repo(tmp_path, db=db)
        sym = db.get_symbol("math_ops.py::discount_price")
        assert sym is not None

        # 1. Reject test that mocks the target function
        mocked_code = (
            "from unittest.mock import patch\n"
            "from math_ops import discount_price\n\n"
            "@patch('math_ops.discount_price', return_value=80)\n"
            "def test_mocked(m):\n"
            "    assert discount_price(100, True) == 80\n"
        )
        rep_mock = evaluate_drafted_test_gate(tmp_path, sym, mocked_code)
        assert rep_mock.status == "REJECTED"
        assert rep_mock.no_mock_verified is False

        # 2. Reject weak tautology test that calls target but kills 0 mutants
        weak_code = (
            "from math_ops import discount_price\n\n"
            "def test_weak():\n"
            "    res = discount_price(50, False)\n"
            "    assert res is None or isinstance(res, int)\n"
        )
        rep_weak = evaluate_drafted_test_gate(tmp_path, sym, weak_code)
        assert rep_weak.status == "REJECTED"
        assert rep_weak.determinism_3x_passed is True
        assert rep_weak.mutants_killed == 0

        # 3. Accept strong deterministic test that passes 3x and kills mutants
        strong_code = (
            "from math_ops import discount_price\n\n"
            "def test_discount_price_vip_and_regular():\n"
            "    assert discount_price(100, True) == 80\n"
            "    assert discount_price(99, True) == 99\n"
            "    assert discount_price(100, False) == 100\n"
        )
        rep_ok = evaluate_drafted_test_gate(
            tmp_path, sym, strong_code, apply_if_accepted=True
        )
        assert rep_ok.status == "ACCEPTED"
        assert rep_ok.ast_call_verified is True
        assert rep_ok.no_mock_verified is True
        assert rep_ok.determinism_3x_passed is True
        assert len(rep_ok.run_durations_ms) == 3
        assert rep_ok.mutants_killed >= 1
        assert (tmp_path / "tests" / "test_generated_discount_price.py").is_file()


def test_generator_dry_run_without_api_keys(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    (tmp_path / "util.py").write_text(
        "def double(x: int) -> int:\n    return x * 2\n",
        encoding="utf-8",
    )
    with GraphDB(tmp_path) as db:
        index_repo(tmp_path, db=db)
        # Simulate diff touching util.py::double
        monkeypatch.setattr(
            "impactlens.generator.analyze_git_diff",
            lambda *a, **kw: DiffAnalysis(
                base="HEAD~1",
                head="HEAD",
                changed_files=["util.py"],
                changes=[
                    SymbolChange(
                        "util.py::double",
                        "util.py",
                        "double",
                        "function",
                        "added",
                        (1, 2),
                    )
                ],
            ),
        )
        reports = generate_and_verify_tests(tmp_path, db=db)
        assert len(reports) == 1
        assert reports[0].status == "DRY_RUN"
        assert reports[0].provider == "dry_run"
