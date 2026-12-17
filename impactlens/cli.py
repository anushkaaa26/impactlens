"""Unified argparse CLI for ImpactLens."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from impactlens.coverage_map import cov_index_repo
from impactlens.db import GraphDB
from impactlens.diff import analyze_git_diff
from impactlens.generator import generate_and_verify_tests
from impactlens.indexer import index_repo
from impactlens.mutator import apply_mutant_temporarily, generate_mutants_for_diff
from impactlens.runner import run_selected_tests
from impactlens.selector import select_tests


def _ensure_indexed(repo: Path, db: GraphDB) -> None:
    stats = db.get_summary_stats()
    if stats["files"] == 0:
        index_repo(repo, db=db)


def _cmd_index(args: argparse.Namespace) -> int:
    repo = Path(args.repo).resolve()
    with GraphDB(repo) as db:
        stats = index_repo(repo, db=db, force=args.force)
        summary = db.get_summary_stats()
    payload = {"index": stats.to_dict(), "graph": summary}
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(
            f"[ImpactLens] Indexed {stats.files_indexed}/{stats.files_total} Python files "
            f"(cached={stats.files_skipped_cached}, pruned={stats.files_pruned}) in {stats.duration_ms:.1f}ms."
        )
        print(
            f"             Graph: {summary['symbols_total']} symbols, {summary['edges_total']} edges."
        )
    return 0


def _cmd_cov_index(args: argparse.Namespace) -> int:
    repo = Path(args.repo).resolve()
    with GraphDB(repo) as db:
        _ensure_indexed(repo, db)
        stats = cov_index_repo(repo, db=db)
    if args.json:
        print(json.dumps(stats.to_dict(), indent=2))
    else:
        if stats.skipped:
            print(f"[ImpactLens] cov-index skipped: {stats.reason}")
        else:
            print(
                f"[ImpactLens] Mapped {stats.dynamic_edges_inserted} dynamic_cov edges "
                f"across {stats.tests_mapped} tests in {stats.duration_ms:.1f}ms."
            )
    return 0


def _cmd_select(args: argparse.Namespace) -> int:
    repo = Path(args.repo).resolve()
    with GraphDB(repo) as db:
        _ensure_indexed(repo, db)
        report = select_tests(
            repo_root=repo,
            base=args.base,
            head=args.head,
            db=db,
            use_dynamic=not args.static_only,
            include_risk_sample=not args.no_risk_sample,
        )
    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        print(
            f"[ImpactLens] Selected {report.selected_count}/{report.total_tests} tests "
            f"({report.selection_pct:.1f}%, skipped={report.skipped_count}) for {args.base}...{args.head}"
        )
        if report.fallback_full_suite:
            print(f"             FALLBACK FULL SUITE: {report.fallback_reason}")
        for t in report.selected_tests:
            dist_str = str(t.distance) if t.distance is not None else "-"
            print(f"  - [{t.selection_reason} | d={dist_str}] {t.test_id}")
            print(f"    path: {t.shortest_path}")
    return 0


def _cmd_run(args: argparse.Namespace) -> int:
    repo = Path(args.repo).resolve()
    with GraphDB(repo) as db:
        _ensure_indexed(repo, db)
        selection = select_tests(
            repo_root=repo,
            base=args.base,
            head=args.head,
            db=db,
        )
        result = run_selected_tests(
            repo_root=repo,
            selection=selection,
            db=db,
            verify_flakes=not args.no_flake_verify,
        )
    if args.json:
        print(
            json.dumps(
                {"selection": selection.to_dict(), "execution": result.to_dict()},
                indent=2,
            )
        )
    else:
        print(
            f"[ImpactLens] Executed {result.executed_count} tests in {result.wall_clock_ms:.1f}ms "
            f"(passed={result.passed_count}, failed={result.failed_count}, "
            f"flaky_order_dependent={result.flaky_count}, skipped={result.skipped_count})"
        )
        if result.flaky_order_dependent:
            print("             Order-dependent flakes isolated & cleared:")
            for fid in result.flaky_order_dependent:
                print(f"               ~ {fid}")
        if result.confirmed_failures:
            print("             Confirmed failures (failed both in subset & isolation):")
            for fid in result.confirmed_failures:
                print(f"               x {fid}")
    return 0 if result.ok else 1


def _cmd_mutate(args: argparse.Namespace) -> int:
    repo = Path(args.repo).resolve()
    diff = analyze_git_diff(repo, base=args.base, head=args.head)
    mutants = generate_mutants_for_diff(
        repo_root=repo,
        base=args.base,
        head=args.head,
        max_mutants=args.max_mutants,
        diff_analysis=diff,
    )
    eval_summary: list[dict] = []
    if args.eval and mutants:
        with GraphDB(repo) as db:
            _ensure_indexed(repo, db)
            selection = select_tests(
                repo_root=repo,
                base=args.base,
                head=args.head,
                db=db,
                diff_analysis=diff,
            )
            for m in mutants:
                with apply_mutant_temporarily(repo, m):
                    run_res = run_selected_tests(
                        repo_root=repo,
                        selection=selection,
                        db=db,
                        verify_flakes=False,
                        record_history=False,
                    )
                eval_summary.append(
                    {
                        **m.to_dict(),
                        "killed_by_selection": not run_res.ok,
                    }
                )

    payload = {
        "base": args.base,
        "head": args.head,
        "mutant_count": len(mutants),
        "mutants": eval_summary if eval_summary else [m.to_dict() for m in mutants],
    }
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(f"[ImpactLens] Generated {len(mutants)} diff-scoped mutants for {args.base}...{args.head}")
        for m in payload["mutants"]:
            status = ""
            if "killed_by_selection" in m:
                status = " [KILLED]" if m["killed_by_selection"] else " [SURVIVED]"
            print(f"  - {m['id']} ({m['file']}:{m['lineno']}) :: {m['description']}{status}")
    return 0


def _cmd_generate(args: argparse.Namespace) -> int:
    repo = Path(args.repo).resolve()
    with GraphDB(repo) as db:
        _ensure_indexed(repo, db)
        reports = generate_and_verify_tests(
            repo_root=repo,
            base=args.base,
            head=args.head,
            db=db,
            apply_if_accepted=args.apply,
        )
    payload = {"generated": [r.to_dict() for r in reports]}
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        if not reports:
            print("[ImpactLens] No uncovered changed production functions found.")
        for r in reports:
            print(f"  - {r.target_symbol_id} [{r.status} | provider={r.provider}]")
            if r.rejection_reason:
                print(f"    reason: {r.rejection_reason}")
            if r.status == "ACCEPTED":
                print(
                    f"    gate: ast={r.ast_call_verified}, no_mock={r.no_mock_verified}, "
                    f"3x={r.determinism_3x_passed}, killed={r.mutants_killed}/{r.mutants_tested}"
                )
    return 0


def _cmd_bench(args: argparse.Namespace) -> int:
    from benchmark.run_bench import run_benchmark

    res = run_benchmark(
        repo_path=args.repo,
        commits=args.commits,
        out_path=args.out,
    )
    if args.json:
        print(json.dumps(res, indent=2))
    else:
        print(
            f"[ImpactLens] Benchmarked {res['commits_evaluated']} commits on {res['repo_name']} -> {args.out}"
        )
        for row in res["strategies"]:
            print(
                f"  - {row['strategy']:34s} | selected={row['tests_selected_pct']:5.1f}% | "
                f"recall={row['mutant_recall_pct']:5.1f}% | saved={row['wall_clock_saved_pct']:5.1f}% | "
                f"idx={row['indexing_overhead_ms']:6.1f}ms"
            )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="impactlens",
        description="Deterministic change-impact test selection & mutation verification engine.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_idx = sub.add_parser("index", help="Index Python AST symbols and static edges into DuckDB")
    p_idx.add_argument("--repo", default=".", help="Repository root path")
    p_idx.add_argument("--force", action="store_true", help="Ignore SHA-256 cache and re-index all files")
    p_idx.add_argument("--json", action="store_true", help="Emit JSON output")
    p_idx.set_defaults(func=_cmd_index)

    p_cov = sub.add_parser("cov-index", help="Run pytest with dynamic_context and ingest .coverage edges")
    p_cov.add_argument("--repo", default=".", help="Repository root path")
    p_cov.add_argument("--json", action="store_true", help="Emit JSON output")
    p_cov.set_defaults(func=_cmd_cov_index)

    p_sel = sub.add_parser("select", help="Select impacted tests and reasoning paths for a git diff")
    p_sel.add_argument("--repo", default=".", help="Repository root path")
    p_sel.add_argument("--base", default="HEAD~1", help="Base git ref")
    p_sel.add_argument("--head", default="HEAD", help="Head git ref")
    p_sel.add_argument("--static-only", action="store_true", help="Disable dynamic_cov edges")
    p_sel.add_argument("--no-risk-sample", action="store_true", help="Disable risk-weighted safety-net sample")
    p_sel.add_argument("--json", action="store_true", help="Emit JSON output")
    p_sel.set_defaults(func=_cmd_select)

    p_run = sub.add_parser("run", help="Run selected tests with isolation flake verification")
    p_run.add_argument("--repo", default=".", help="Repository root path")
    p_run.add_argument("--base", default="HEAD~1", help="Base git ref")
    p_run.add_argument("--head", default="HEAD", help="Head git ref")
    p_run.add_argument("--no-flake-verify", action="store_true", help="Disable isolation rerun on failures")
    p_run.add_argument("--json", action="store_true", help="Emit JSON output")
    p_run.set_defaults(func=_cmd_run)

    p_mut = sub.add_parser("mutate", help="Generate diff-scoped AST mutants (max 8 across 5 operators)")
    p_mut.add_argument("--repo", default=".", help="Repository root path")
    p_mut.add_argument("--base", default="HEAD~1", help="Base git ref")
    p_mut.add_argument("--head", default="HEAD", help="Head git ref")
    p_mut.add_argument("--max-mutants", type=int, default=8, help="Max mutants per commit")
    p_mut.add_argument("--eval", action="store_true", help="Evaluate mutants against selected tests")
    p_mut.add_argument("--json", action="store_true", help="Emit JSON output")
    p_mut.set_defaults(func=_cmd_mutate)

    p_gen = sub.add_parser("generate", help="Draft and mutation-gate tests for uncovered changed functions")
    p_gen.add_argument("--repo", default=".", help="Repository root path")
    p_gen.add_argument("--base", default="HEAD~1", help="Base git ref")
    p_gen.add_argument("--head", default="HEAD", help="Head git ref")
    p_gen.add_argument("--apply", action="store_true", help="Write ACCEPTED tests into tests/")
    p_gen.add_argument("--json", action="store_true", help="Emit JSON output")
    p_gen.set_defaults(func=_cmd_generate)

    p_bench = sub.add_parser("bench", help="Benchmark 5 selection strategies across historical commits")
    p_bench.add_argument("--repo", required=True, help="Target git repository path")
    p_bench.add_argument("--commits", type=int, default=20, help="Number of commit pairs to replay")
    p_bench.add_argument("--out", default="benchmark/results/bench.json", help="Output JSON tearsheet path")
    p_bench.add_argument("--json", action="store_true", help="Emit JSON output")
    p_bench.set_defaults(func=_cmd_bench)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
