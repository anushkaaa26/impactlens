"""End-to-end CLI tests for impactlens index, select, mutate, and generate commands."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess

from impactlens.cli import main


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True)


def test_cli_index_select_mutate_generate_json(tmp_path: Path, capsys) -> None:
    _git(tmp_path, "init")
    _git(tmp_path, "config", "user.email", "cli@impactlens.dev")
    _git(tmp_path, "config", "user.name", "CLI Test")

    (tmp_path / "billing.py").write_text(
        "def compute_tax(amount: int) -> int:\n"
        "    if amount > 10:\n"
        "        return amount + 2\n"
        "    return amount\n",
        encoding="utf-8",
    )
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_billing.py").write_text(
        "from billing import compute_tax\n\n"
        "def test_compute_tax():\n"
        "    assert compute_tax(20) == 22\n",
        encoding="utf-8",
    )
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-m", "initial")

    (tmp_path / "billing.py").write_text(
        "def compute_tax(amount: int) -> int:\n"
        "    if amount >= 10:\n"
        "        return amount + 3\n"
        "    return amount\n",
        encoding="utf-8",
    )
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-m", "update tax threshold")

    assert main(["index", "--repo", str(tmp_path), "--json"]) == 0
    idx_out = json.loads(capsys.readouterr().out)
    assert idx_out["index"]["files_indexed"] == 2

    assert main(["select", "--repo", str(tmp_path), "--base", "HEAD~1", "--head", "HEAD", "--json"]) == 0
    sel_out = json.loads(capsys.readouterr().out)
    assert sel_out["selected_count"] == 1
    assert sel_out["selected_tests"][0]["test_id"] == "tests/test_billing.py::test_compute_tax"

    assert main(["mutate", "--repo", str(tmp_path), "--base", "HEAD~1", "--head", "HEAD", "--json"]) == 0
    mut_out = json.loads(capsys.readouterr().out)
    assert mut_out["mutant_count"] >= 2

    assert main(["generate", "--repo", str(tmp_path), "--base", "HEAD~1", "--head", "HEAD", "--json"]) == 0
    gen_out = json.loads(capsys.readouterr().out)
    assert gen_out["generated"] == []
