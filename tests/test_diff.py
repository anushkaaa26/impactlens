"""Tests for git diff parser, change classifier, and full-suite fallback triggers."""

from __future__ import annotations

from pathlib import Path
import subprocess

from impactlens.diff import (
    analyze_git_diff,
    classify_file_diff,
    is_critical_config_file,
    parse_unified_diff,
)


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    )
    return proc.stdout.strip()


def _init_git_repo(repo: Path) -> None:
    _git(repo, "init")
    _git(repo, "config", "user.email", "test@impactlens.dev")
    _git(repo, "config", "user.name", "ImpactLens Test")


def test_parse_unified_diff_hunks() -> None:
    sample = (
        "diff --git a/app.py b/app.py\n"
        "index 1111111..2222222 100644\n"
        "--- a/app.py\n"
        "+++ b/app.py\n"
        "@@ -10 +10,2 @@ def parse():\n"
        "-    return 1\n"
        "+    x = 2\n"
        "+    return x\n"
    )
    files = parse_unified_diff(sample)
    assert len(files) == 1
    assert files[0].path == "app.py"
    assert len(files[0].hunks) == 1
    hunk = files[0].hunks[0]
    assert hunk.old_range == (10, 10)
    assert hunk.new_range == (10, 11)
    assert hunk.removed_lines == ("    return 1",)
    assert hunk.added_lines == ("    x = 2", "    return x")


def test_critical_config_fallback_triggers() -> None:
    critical_paths = [
        "conftest.py",
        "tests/conftest.py",
        "pyproject.toml",
        "setup.cfg",
        "setup.py",
        "requirements.txt",
        "pytest.ini",
        ".github/workflows/ci.yml",
    ]
    for p in critical_paths:
        assert is_critical_config_file(p), f"Expected critical config fallback for {p}"
        fdiffs = parse_unified_diff(
            f"diff --git a/{p} b/{p}\n--- a/{p}\n+++ b/{p}\n@@ -1 +1 @@\n-a\n+b\n"
        )
        _, reasons, _ = classify_file_diff(fdiffs[0], None, None)
        assert reasons, f"Missing fallback reason for {p}"


def test_change_classification_in_real_git_repo(tmp_path: Path) -> None:
    _init_git_repo(tmp_path)
    mod_file = tmp_path / "calc.py"
    mod_file.write_text(
        "FACTOR = 1\n\n"
        "def add(a: int, b: int) -> int:\n"
        "    return a + b\n\n"
        "def old_fn(x: int) -> int:\n"
        "    return x * 2\n",
        encoding="utf-8",
    )
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-m", "base")

    # Commit 2: body_only change inside add()
    mod_file.write_text(
        "FACTOR = 1\n\n"
        "def add(a: int, b: int) -> int:\n"
        "    total = a + b\n"
        "    return total\n\n"
        "def old_fn(x: int) -> int:\n"
        "    return x * 2\n",
        encoding="utf-8",
    )
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-m", "body only")
    d1 = analyze_git_diff(tmp_path, "HEAD~1", "HEAD")
    assert not d1.fallback_full_suite
    assert not d1.has_signature_change
    assert any(c.symbol_id == "calc.py::add" and c.change_type == "body_only" for c in d1.changes)

    # Commit 3: signature_change + added + deleted
    mod_file.write_text(
        "FACTOR = 1\n\n"
        "def add(a: int, b: int, bias: int = 0) -> int:\n"
        "    total = a + b + bias\n"
        "    return total\n\n"
        "def new_fn(z: int) -> int:\n"
        "    return z + 1\n",
        encoding="utf-8",
    )
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-m", "sig add del")
    d2 = analyze_git_diff(tmp_path, "HEAD~1", "HEAD")
    assert d2.has_signature_change
    types_by_id = {c.symbol_id: c.change_type for c in d2.changes}
    assert types_by_id["calc.py::add"] == "signature_change"
    assert types_by_id["calc.py::new_fn"] == "added"
    assert types_by_id["calc.py::old_fn"] == "deleted"
    assert not d2.fallback_full_suite

    # Commit 4: module-level constant change -> fallback_full_suite = True
    mod_file.write_text(
        "FACTOR = 99\n\n"
        "def add(a: int, b: int, bias: int = 0) -> int:\n"
        "    total = a + b + bias\n"
        "    return total\n\n"
        "def new_fn(z: int) -> int:\n"
        "    return z + 1\n",
        encoding="utf-8",
    )
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-m", "module constant change")
    d3 = analyze_git_diff(tmp_path, "HEAD~1", "HEAD")
    assert d3.fallback_full_suite
    assert d3.fallback_reason is not None
    assert any(c.change_type == "module_level" for c in d3.changes)
