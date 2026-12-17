"""Optional LLM test drafter isolated behind a deterministic AST, 3x-run, and mutation gate."""

from __future__ import annotations

import ast
from dataclasses import asdict, dataclass, field
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from typing import Callable, Optional
import urllib.error
import urllib.request

from impactlens.db import GraphDB, SymbolRecord
from impactlens.diff import DiffAnalysis, analyze_git_diff
from impactlens.indexer import is_test_file
from impactlens.mutator import Mutant, apply_mutant_temporarily, generate_mutants_for_source


@dataclass
class GateReport:
    """Detailed verification trace for a drafted test candidate."""

    target_symbol_id: str
    target_function: str
    target_file: str
    provider: str  # openai | groq | custom | dry_run
    status: str  # ACCEPTED | REJECTED | DRY_RUN
    ast_call_verified: bool = False
    no_mock_verified: bool = False
    determinism_3x_passed: bool = False
    run_durations_ms: list[float] = field(default_factory=list)
    mutants_tested: int = 0
    mutants_killed: int = 0
    killed_mutant_ids: list[str] = field(default_factory=list)
    rejection_reason: str | None = None
    drafted_test_code: str = ""
    saved_path: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def find_uncovered_changed_functions(
    repo_root: Path | str = ".",
    base: str = "HEAD~1",
    head: str = "HEAD",
    db: GraphDB | None = None,
    diff_analysis: DiffAnalysis | None = None,
) -> list[SymbolRecord]:
    """Identify changed production functions that have zero covering tests in the graph."""
    root = Path(repo_root).resolve()
    own_db = db is None
    graph_db = db or GraphDB(root)

    try:
        diff = diff_analysis or analyze_git_diff(root, base=base, head=head)
        all_tests = {t.id for t in graph_db.get_all_tests()}
        all_edges = graph_db.get_all_edges()

        # Build reverse lookup for quick check of direct/transitive covering tests
        rev_adj: dict[str, list[str]] = {}
        for e in all_edges:
            if e.edge_type in ("dynamic_cov", "call", "fixture"):
                rev_adj.setdefault(e.dst_id, []).append(e.src_id)

        uncovered: list[SymbolRecord] = []
        seen: set[str] = set()
        for chg in diff.changes:
            if chg.kind != "function" or chg.change_type == "deleted":
                continue
            if is_test_file(chg.file) or Path(chg.file).name == "conftest.py":
                continue
            if chg.symbol_id in seen:
                continue
            seen.add(chg.symbol_id)

            sym = graph_db.get_symbol(chg.symbol_id)
            if sym is None:
                continue

            # BFS up to depth 3 to see if ANY test covers or calls this function
            covered = False
            visited = {chg.symbol_id}
            frontier = [chg.symbol_id]
            for _ in range(3):
                next_frontier: list[str] = []
                for nid in frontier:
                    neighbors = list(rev_adj.get(nid, []))
                    if nid == chg.symbol_id:
                        neighbors.extend(rev_adj.get(f"*::{sym.name}", []))
                    for src in neighbors:
                        if src in all_tests:
                            covered = True
                            break
                        if src not in visited:
                            visited.add(src)
                            next_frontier.append(src)
                    if covered:
                        break
                if covered or not next_frontier:
                    break
                frontier = next_frontier

            if not covered:
                uncovered.append(sym)

        return uncovered
    finally:
        if own_db:
            graph_db.close()


def verify_test_ast(
    test_code: str,
    target_function_name: str,
) -> tuple[bool, bool, str | None]:
    """Verify via AST that test_code calls target_function_name and does not mock it.

    Returns (ast_call_verified, no_mock_verified, failure_reason).
    """
    try:
        tree = ast.parse(test_code)
    except SyntaxError as exc:
        return False, False, f"Drafted test has SyntaxError at line {exc.lineno}: {exc.msg}"

    test_funcs = [
        n
        for n in ast.walk(tree)
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        and n.name.startswith("test_")
    ]
    if not test_funcs:
        return False, False, "Drafted code does not define any test_* function."

    # Reject local shadowing / redefinition of the target function
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == target_function_name:
            return False, False, f"Drafted test redefines target function '{target_function_name}'."
        if isinstance(node, ast.Assign):
            for tgt in node.targets:
                if isinstance(tgt, ast.Name) and tgt.id == target_function_name:
                    return False, False, f"Drafted test shadows/overwrites target function '{target_function_name}'."

    # Detect mocking/patching of target_function_name
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            fn_name = ""
            if isinstance(node.func, ast.Name):
                fn_name = node.func.id
            elif isinstance(node.func, ast.Attribute):
                fn_name = node.func.attr

            if fn_name in ("patch", "object", "setattr"):
                for arg in node.args:
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                        if (
                            arg.value == target_function_name
                            or arg.value.endswith(f".{target_function_name}")
                            or arg.value.endswith(f"::{target_function_name}")
                        ):
                            return (
                                False,
                                False,
                                f"Mocking/patching target function '{target_function_name}' is forbidden.",
                            )
                for kw in node.keywords:
                    if kw.arg in ("target", "attribute", "name") and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                        if target_function_name in kw.value.value:
                            return (
                                False,
                                False,
                                f"Mocking/patching target function '{target_function_name}' is forbidden.",
                            )

    # Verify target function is genuinely called inside a test_* function and has assertions
    calls_target = False
    has_assertion = False
    for tf in test_funcs:
        for node in ast.walk(tf):
            if isinstance(node, ast.Assert):
                has_assertion = True
            elif isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name) and node.func.id == target_function_name:
                    calls_target = True
                elif isinstance(node.func, ast.Attribute):
                    if node.func.attr == target_function_name:
                        calls_target = True
                    elif node.func.attr in ("raises", "warns"):
                        has_assertion = True

    if not calls_target:
        return (
            False,
            True,
            f"Drafted test does not call target function '{target_function_name}'.",
        )
    if not has_assertion:
        return (
            False,
            True,
            "Drafted test contains no assert statement or pytest.raises check.",
        )
    return True, True, None


def _run_drafted_test_once(
    repo_root: Path,
    test_file_path: Path,
    timeout_s: float = 2.0,
) -> tuple[bool, float, str]:
    env = os.environ.copy()
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{repo_root}{os.pathsep}{existing_pp}" if existing_pp else str(repo_root)
    # Prevent slow third-party pytest entry-point plugin scanning (e.g. testmon) in isolated gate
    env.setdefault("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    env.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    t0 = time.perf_counter()
    try:
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                str(test_file_path),
                "-p",
                "no:cacheprovider",
                "-q",
                "--no-header",
                "--tb=short",
            ],
            cwd=repo_root,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout_s,
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return proc.returncode == 0, round(elapsed_ms, 2), (proc.stdout + proc.stderr).strip()
    except subprocess.TimeoutExpired:
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return False, round(elapsed_ms, 2), f"Timed out after {timeout_s:.1f}s"


def evaluate_drafted_test_gate(
    repo_root: Path | str,
    target_symbol: SymbolRecord,
    drafted_test_code: str,
    provider: str = "custom",
    timeout_s: float = 2.0,
    apply_if_accepted: bool = False,
) -> GateReport:
    """Run the SentinelSQL-style deterministic gate: AST check -> 3x isolation -> mutation gate."""
    root = Path(repo_root).resolve()
    report = GateReport(
        target_symbol_id=target_symbol.id,
        target_function=target_symbol.name,
        target_file=target_symbol.file,
        provider=provider,
        status="REJECTED",
        drafted_test_code=drafted_test_code,
    )

    # Gate 1: AST verification (calls target function, no mocking)
    ast_ok, no_mock_ok, ast_err = verify_test_ast(drafted_test_code, target_symbol.name)
    report.ast_call_verified = ast_ok
    report.no_mock_verified = no_mock_ok
    if not ast_ok or not no_mock_ok:
        report.rejection_reason = ast_err or "AST verification failed."
        return report

    # Prepare mutants for the target function BEFORE running isolation checks
    target_path = root / target_symbol.file
    if not target_path.is_file():
        report.rejection_reason = f"Target file {target_symbol.file} not found."
        return report

    target_source = target_path.read_text(encoding="utf-8", errors="replace")
    func_lines = set(range(target_symbol.start_line, target_symbol.end_line + 1))
    mutants: list[Mutant] = generate_mutants_for_source(
        file_path=target_symbol.file,
        source=target_source,
        diff_lines=func_lines,
        max_mutants=8,
    )
    if not mutants:
        report.rejection_reason = (
            f"No mutable AST sites found inside {target_symbol.name} "
            f"(lines {target_symbol.start_line}-{target_symbol.end_line})."
        )
        return report

    with tempfile.TemporaryDirectory() as tmpdir:
        cand_path = Path(tmpdir) / f"test_generated_{target_symbol.name}.py"
        cand_path.write_text(drafted_test_code, encoding="utf-8")

        # Gate 2: 3 consecutive passes in isolation within timeout_s (2.0s)
        durations: list[float] = []
        for run_idx in range(1, 4):
            passed, dur_ms, output = _run_drafted_test_once(
                root, cand_path, timeout_s=timeout_s
            )
            durations.append(dur_ms)
            if not passed:
                report.run_durations_ms = durations
                report.determinism_3x_passed = False
                report.rejection_reason = (
                    f"Determinism gate failed on run {run_idx}/3: {output[:240]}"
                )
                return report

        report.run_durations_ms = durations
        report.determinism_3x_passed = True

        # Gate 3: Must kill at least 1 AST mutant produced by mutator.py on that function
        killed_ids: list[str] = []
        for mutant in mutants:
            with apply_mutant_temporarily(root, mutant):
                passed_on_mutant, _, _ = _run_drafted_test_once(
                    root, cand_path, timeout_s=timeout_s
                )
            if not passed_on_mutant:
                killed_ids.append(mutant.id)

        report.mutants_tested = len(mutants)
        report.mutants_killed = len(killed_ids)
        report.killed_mutant_ids = killed_ids

        if not killed_ids:
            report.status = "REJECTED"
            report.rejection_reason = (
                f"Mutation gate failed: test passed on all {len(mutants)} mutants "
                f"of {target_symbol.name} (0 mutants killed)."
            )
            return report

    report.status = "ACCEPTED"
    report.rejection_reason = None

    if apply_if_accepted:
        out_dir = root / "tests"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file = out_dir / f"test_generated_{target_symbol.name}.py"
        out_file.write_text(drafted_test_code, encoding="utf-8")
        report.saved_path = out_file.relative_to(root).as_posix()

    return report


def _build_llm_prompt(target_symbol: SymbolRecord, source_snippet: str) -> str:
    module_import = ".".join(Path(target_symbol.file).with_suffix("").parts)
    return (
        "Write a concise, deterministic pytest unit test file (Python 3.11+) for the following "
        f"function `{target_symbol.name}` from `{target_symbol.file}` (importable as `{module_import}`).\n"
        "Requirements:\n"
        "- Output ONLY valid Python code (no markdown fences).\n"
        "- Directly import and call the target function with concrete inputs and assert exact return values.\n"
        "- Do NOT mock, patch, or stub the target function.\n"
        "- Keep execution fast (<0.5s) and strictly deterministic (no network, sleep, or randomness).\n\n"
        f"Target source:\n{source_snippet}\n"
    )


def _strip_code_fences(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        return "\n".join(lines).strip() + "\n"
    return text + "\n"


def _call_chat_completions(
    url: str,
    api_key: str,
    model: str,
    prompt: str,
    timeout_s: float = 20.0,
) -> str:
    payload = json.dumps(
        {
            "model": model,
            "temperature": 0.1,
            "messages": [
                {
                    "role": "system",
                    "content": "You write deterministic, minimal pytest unit tests in pure Python.",
                },
                {"role": "user", "content": prompt},
            ],
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    content = data["choices"][0]["message"]["content"]
    return _strip_code_fences(content)


def draft_test_with_llm(
    target_symbol: SymbolRecord,
    source_snippet: str,
) -> tuple[str, str | None, str | None]:
    """Call OpenAI or Groq if API key is configured; otherwise return dry-run stub notice.

    Returns (provider, drafted_code_or_none, dry_run_message_or_none).
    """
    prompt = _build_llm_prompt(target_symbol, source_snippet)

    openai_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if openai_key:
        model = os.environ.get("IMPACTLENS_OPENAI_MODEL", "gpt-4o-mini")
        code = _call_chat_completions(
            "https://api.openai.com/v1/chat/completions",
            openai_key,
            model,
            prompt,
        )
        return "openai", code, None

    groq_key = os.environ.get("GROQ_API_KEY", "").strip()
    if groq_key:
        model = os.environ.get("IMPACTLENS_GROQ_MODEL", "llama-3.3-70b-versatile")
        code = _call_chat_completions(
            "https://api.groq.com/openai/v1/chat/completions",
            groq_key,
            model,
            prompt,
        )
        return "groq", code, None

    return (
        "dry_run",
        None,
        "Dry-run stub: neither OPENAI_API_KEY nor GROQ_API_KEY is set. "
        "Skipping external LLM call; deterministic gate remains ready.",
    )


def generate_and_verify_tests(
    repo_root: Path | str = ".",
    base: str = "HEAD~1",
    head: str = "HEAD",
    db: GraphDB | None = None,
    apply_if_accepted: bool = False,
    custom_drafter: Callable[[SymbolRecord, str], str] | None = None,
) -> list[GateReport]:
    """Find uncovered changed functions, draft tests via optional LLM/custom drafter, and gate them."""
    root = Path(repo_root).resolve()
    uncovered = find_uncovered_changed_functions(
        repo_root=root, base=base, head=head, db=db
    )
    reports: list[GateReport] = []

    for sym in uncovered:
        fpath = root / sym.file
        if not fpath.is_file():
            continue
        lines = fpath.read_text(encoding="utf-8", errors="replace").splitlines()
        snippet = "\n".join(lines[max(0, sym.start_line - 1) : sym.end_line])

        if custom_drafter is not None:
            code = custom_drafter(sym, snippet)
            reports.append(
                evaluate_drafted_test_gate(
                    repo_root=root,
                    target_symbol=sym,
                    drafted_test_code=code,
                    provider="custom",
                    apply_if_accepted=apply_if_accepted,
                )
            )
            continue

        provider, drafted_code, dry_msg = draft_test_with_llm(sym, snippet)
        if drafted_code is None:
            reports.append(
                GateReport(
                    target_symbol_id=sym.id,
                    target_function=sym.name,
                    target_file=sym.file,
                    provider=provider,
                    status="DRY_RUN",
                    rejection_reason=dry_msg,
                )
            )
        else:
            reports.append(
                evaluate_drafted_test_gate(
                    repo_root=root,
                    target_symbol=sym,
                    drafted_test_code=drafted_code,
                    provider=provider,
                    apply_if_accepted=apply_if_accepted,
                )
            )

    return reports
