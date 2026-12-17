"""Hybrid reverse-BFS test selector, shortest-path tracer, and risk-weighted sampler."""

from __future__ import annotations

from collections import deque
from dataclasses import asdict, dataclass, field
import hashlib
from pathlib import Path
import subprocess
from typing import Optional

from impactlens.db import EdgeRecord, GraphDB, SymbolRecord, TestHistoryRecord
from impactlens.diff import DiffAnalysis, analyze_git_diff


@dataclass
class SelectedTest:
    """One selected test with provenance, shortest reasoning path, and ranking metadata."""

    test_id: str
    selection_reason: str  # dynamic_cov | static_fallback | risk_sample | full_suite_fallback
    shortest_path: str
    distance: Optional[int]
    fail_count: int = 0
    avg_duration_ms: float = 0.0
    risk_score: float = 0.0
    change_type: str = ""
    path_nodes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class SelectionReport:
    """Full output of ImpactLens test selection for a diff."""

    base: str
    head: str
    total_tests: int
    selected_count: int
    skipped_count: int
    selection_pct: float
    fallback_full_suite: bool
    fallback_reason: str | None
    has_signature_change: bool
    bfs_depth_used: int
    changed_symbols: list[dict]
    selected_tests: list[SelectedTest]
    skipped_tests: list[str]
    graph_nodes: list[dict]
    graph_edges: list[dict]

    def to_dict(self) -> dict:
        return {
            "base": self.base,
            "head": self.head,
            "total_tests": self.total_tests,
            "selected_count": self.selected_count,
            "skipped_count": self.skipped_count,
            "selection_pct": round(self.selection_pct, 2),
            "fallback_full_suite": self.fallback_full_suite,
            "fallback_reason": self.fallback_reason,
            "has_signature_change": self.has_signature_change,
            "bfs_depth_used": self.bfs_depth_used,
            "changed_symbols": self.changed_symbols,
            "selected_tests": [t.to_dict() for t in self.selected_tests],
            "skipped_tests": self.skipped_tests,
            "graph_nodes": self.graph_nodes,
            "graph_edges": self.graph_edges,
        }


def _format_symbol_label(sym_id: str, symbols_by_id: dict[str, SymbolRecord]) -> str:
    sym = symbols_by_id.get(sym_id)
    if sym is not None:
        if sym.kind == "function":
            return f"{sym.name}()"
        if sym.kind == "test":
            return sym.name
        if sym.kind == "class":
            return sym.name
        if sym.kind == "module":
            return sym.file
    # Fallback parsing from symbol id string
    if sym_id.startswith("mod::"):
        return sym_id[5:]
    if sym_id.startswith("*::"):
        return f"{sym_id[3:]}()"
    short = sym_id.split("::")[-1]
    return short if short.startswith("test_") else f"{short}()"


def _compute_recent_file_churn(repo_root: Path, lookback_commits: int = 30) -> dict[str, int]:
    """Count recent git commit touches per file path (deterministic, empty if no git history)."""
    proc = subprocess.run(
        ["git", "log", f"-n{lookback_commits}", "--name-only", "--pretty=format:"],
        cwd=repo_root,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        return {}
    counts: dict[str, int] = {}
    for raw in proc.stdout.splitlines():
        p = raw.strip()
        if p:
            counts[p] = counts.get(p, 0) + 1
    return counts


def _deterministic_tiebreaker(seed: str, test_id: str) -> float:
    digest = hashlib.sha256(f"{seed}:{test_id}".encode("utf-8")).hexdigest()
    return int(digest[:8], 16) / float(0xFFFFFFFF)


def select_tests(
    repo_root: Path | str = ".",
    base: str = "HEAD~1",
    head: str = "HEAD",
    db: GraphDB | None = None,
    diff_analysis: DiffAnalysis | None = None,
    use_dynamic: bool = True,
    include_risk_sample: bool = True,
    base_static_depth: int = 2,
    signature_static_depth: int = 4,
) -> SelectionReport:
    """Select impacted tests using hybrid reverse-BFS and risk-weighted sampling."""
    root = Path(repo_root).resolve()
    own_db = db is None
    graph_db = db or GraphDB(root)

    try:
        diff = diff_analysis or analyze_git_diff(root, base=base, head=head)
        all_symbols = graph_db.get_symbols()
        symbols_by_id = {s.id: s for s in all_symbols}
        all_tests = [s for s in all_symbols if s.kind == "test"]
        test_ids_set = {t.id for t in all_tests}
        tests_by_file: dict[str, list[SymbolRecord]] = {}
        for t in all_tests:
            tests_by_file.setdefault(t.file, []).append(t)

        all_edges = graph_db.get_all_edges()
        history_map: dict[str, TestHistoryRecord] = graph_db.get_test_history()
        fixture_sharing = graph_db.get_fixture_sharing_counts()

        # Build reverse adjacency index: dst_id -> list[EdgeRecord]
        rev_adj: dict[str, list[EdgeRecord]] = {}
        fwd_adj: dict[str, list[EdgeRecord]] = {}
        for edge in all_edges:
            if not use_dynamic and edge.source == "dynamic":
                continue
            rev_adj.setdefault(edge.dst_id, []).append(edge)
            fwd_adj.setdefault(edge.src_id, []).append(edge)

        # Effective static BFS depth (signature changes broaden static reverse-BFS depth >= 2)
        eff_static_depth = (
            max(signature_static_depth, 2)
            if diff.has_signature_change
            else max(base_static_depth, 1)
        )

        # Seed BFS from all changed symbols
        # Queue element: (node_id, path_nodes, has_dynamic_edge, static_hops, seed_change_type)
        best_hit: dict[str, tuple[int, str, list[str], str]] = {}
        # value: (distance, selection_reason, path_nodes, seed_change_type)

        visited_depth: dict[str, int] = {}
        queue: deque[tuple[str, list[str], bool, int, str]] = deque()
        traversed_edges: list[EdgeRecord] = []
        changed_symbol_ids: list[str] = []
        changed_symbol_types: dict[str, str] = {}

        for chg in diff.changes:
            changed_symbol_ids.append(chg.symbol_id)
            changed_symbol_types[chg.symbol_id] = chg.change_type
            # Direct test edit / addition
            if chg.symbol_id in test_ids_set:
                best_hit[chg.symbol_id] = (
                    0,
                    "static_fallback",
                    [chg.symbol_id],
                    chg.change_type,
                )
            visited_depth[chg.symbol_id] = 0
            queue.append((chg.symbol_id, [chg.symbol_id], False, 0, chg.change_type))

        while queue:
            cur_id, path, saw_dynamic, static_hops, seed_ctype = queue.popleft()
            cur_sym = symbols_by_id.get(cur_id)

            # Gather incoming edges directly matching cur_id
            incoming: list[EdgeRecord] = list(rev_adj.get(cur_id, []))

            # Also match wildcard edges *::<name> when cur_sym is a concrete function/class
            if cur_sym is not None and cur_sym.kind in ("function", "class"):
                wildcard_key = f"*::{cur_sym.name}"
                incoming.extend(rev_adj.get(wildcard_key, []))

            # Inherited method propagation: if Base::method changed, walk subclasses Sub::method
            if cur_sym is not None and cur_sym.kind == "function" and "::" in cur_id:
                parts = cur_id.split("::")
                if len(parts) >= 3:
                    parent_cls_id = "::".join(parts[:-1])
                    method_name = parts[-1]
                    for inh_edge in rev_adj.get(parent_cls_id, []):
                        if inh_edge.edge_type == "inherit":
                            sub_cls = inh_edge.src_id
                            sub_method = f"{sub_cls}::{method_name}"
                            if sub_method in symbols_by_id:
                                incoming.append(
                                    EdgeRecord(
                                        src_id=sub_method,
                                        dst_id=cur_id,
                                        edge_type="inherit",
                                        source="static",
                                    )
                                )
                            incoming.append(
                                EdgeRecord(
                                    src_id=sub_cls,
                                    dst_id=cur_id,
                                    edge_type="inherit",
                                    source="static",
                                )
                            )

            for edge in incoming:
                nxt = edge.src_id
                if nxt in path:
                    continue

                is_dyn_edge = edge.edge_type == "dynamic_cov"
                # Filter import edges so body_only edits don't explode across whole modules
                if edge.edge_type == "import":
                    is_mod_or_sig = (
                        (cur_sym is not None and cur_sym.kind == "module")
                        or seed_ctype in ("signature_change", "deleted", "module_level")
                    )
                    if not is_mod_or_sig:
                        continue

                nxt_static_hops = static_hops if is_dyn_edge else static_hops + 1
                if not is_dyn_edge and nxt_static_hops > eff_static_depth:
                    continue

                nxt_path = path + [nxt]
                nxt_dist = len(nxt_path) - 1
                nxt_saw_dyn = saw_dynamic or is_dyn_edge
                traversed_edges.append(edge)

                # If we reached a test file module via import/module_level/deleted/sig, attach its tests
                nxt_sym = symbols_by_id.get(nxt)
                if (
                    nxt_sym is not None
                    and nxt_sym.kind == "module"
                    and nxt_sym.file in tests_by_file
                ):
                    for t in tests_by_file[nxt_sym.file]:
                        t_path = nxt_path + [t.id]
                        t_dist = len(t_path) - 1
                        prev = best_hit.get(t.id)
                        if prev is None or t_dist < prev[0]:
                            best_hit[t.id] = (t_dist, "static_fallback", t_path, seed_ctype)

                if nxt in test_ids_set:
                    reason = "dynamic_cov" if is_dyn_edge or nxt_saw_dyn else "static_fallback"
                    prev = best_hit.get(nxt)
                    # Prefer shorter distance; on tie prefer dynamic_cov over static_fallback
                    if prev is None or nxt_dist < prev[0] or (
                        nxt_dist == prev[0]
                        and reason == "dynamic_cov"
                        and prev[1] != "dynamic_cov"
                    ):
                        best_hit[nxt] = (nxt_dist, reason, nxt_path, seed_ctype)

                prev_depth = visited_depth.get(nxt)
                if prev_depth is None or nxt_dist < prev_depth:
                    visited_depth[nxt] = nxt_dist
                    queue.append((nxt, nxt_path, nxt_saw_dyn, nxt_static_hops, seed_ctype))

        selected_list: list[SelectedTest] = []
        selected_ids: set[str] = set()

        for test_id, (dist, reason, path_nodes, ctype) in best_hit.items():
            hist = history_map.get(test_id)
            fail_count = hist.fail_count if hist else 0
            avg_dur = hist.avg_duration_ms if hist else 0.0
            formatted_path = " ← ".join(
                _format_symbol_label(nid, symbols_by_id) for nid in path_nodes
            )
            selected_ids.add(test_id)
            selected_list.append(
                SelectedTest(
                    test_id=test_id,
                    selection_reason=reason,
                    shortest_path=formatted_path,
                    distance=dist,
                    fail_count=fail_count,
                    avg_duration_ms=avg_dur,
                    change_type=ctype,
                    path_nodes=path_nodes,
                )
            )

        # Full-suite fallback mode
        if diff.fallback_full_suite:
            reason_str = diff.fallback_reason or "fallback triggered"
            for t in all_tests:
                if t.id in selected_ids:
                    continue
                hist = history_map.get(t.id)
                fail_count = hist.fail_count if hist else 0
                avg_dur = hist.avg_duration_ms if hist else 0.0
                selected_ids.add(t.id)
                selected_list.append(
                    SelectedTest(
                        test_id=t.id,
                        selection_reason="full_suite_fallback",
                        shortest_path=f"full_suite_fallback({reason_str})",
                        distance=None,
                        fail_count=fail_count,
                        avg_duration_ms=avg_dur,
                        change_type="module_level",
                        path_nodes=[],
                    )
                )
        elif include_risk_sample:
            # Risk-weighted safety-net sampling from remaining unselected tests
            unselected = [t for t in all_tests if t.id not in selected_ids]
            if unselected:
                target_k = min(len(unselected), max(15, int(0.05 * len(unselected))))
                churn_map = _compute_recent_file_churn(root)
                seed = f"{base}:{head}"

                scored: list[tuple[float, float, SymbolRecord, dict[str, float]]] = []
                for t in unselected:
                    hist = history_map.get(t.id)
                    fails = float(hist.fail_count) if hist else 0.0
                    # Churn from test's file + directly depended-on files
                    dep_files = {t.file}
                    for e in fwd_adj.get(t.id, []):
                        dsym = symbols_by_id.get(e.dst_id)
                        if dsym:
                            dep_files.add(dsym.file)
                    churn = float(sum(churn_map.get(f, 0) for f in dep_files))
                    shared_fix = float(fixture_sharing.get(t.id, 0))

                    risk_score = round(
                        1.0 + 3.0 * fails + 1.5 * churn + 0.5 * shared_fix, 3
                    )
                    tie = _deterministic_tiebreaker(seed, t.id)
                    scored.append(
                        (
                            risk_score,
                            tie,
                            t,
                            {
                                "fail_count": fails,
                                "churn": churn,
                                "fixtures": shared_fix,
                            },
                        )
                    )

                scored.sort(key=lambda item: (-item[0], item[1], item[2].id))
                for risk_score, _, t, meta in scored[:target_k]:
                    hist = history_map.get(t.id)
                    fail_count = hist.fail_count if hist else 0
                    avg_dur = hist.avg_duration_ms if hist else 0.0
                    selected_ids.add(t.id)
                    selected_list.append(
                        SelectedTest(
                            test_id=t.id,
                            selection_reason="risk_sample",
                            shortest_path=(
                                f"risk_sample(score={risk_score:.2f}, "
                                f"fails={int(meta['fail_count'])}, "
                                f"churn={int(meta['churn'])}, "
                                f"fixtures={int(meta['fixtures'])})"
                            ),
                            distance=None,
                            fail_count=fail_count,
                            avg_duration_ms=avg_dur,
                            risk_score=risk_score,
                            change_type="risk_sample",
                            path_nodes=[t.id],
                        )
                    )

        # Rank selected tests by shortest graph distance, then fail_count desc, then avg_duration_ms asc
        selected_list.sort(
            key=lambda s: (
                0 if s.distance is not None else 1,
                s.distance if s.distance is not None else 10**9,
                -s.fail_count,
                s.avg_duration_ms,
                s.test_id,
            )
        )

        skipped_tests = sorted(t.id for t in all_tests if t.id not in selected_ids)
        total_tests = len(all_tests)
        selected_count = len(selected_list)
        selection_pct = (selected_count / total_tests * 100.0) if total_tests > 0 else 0.0

        # Build visual graph slice for API & dashboard
        selected_by_id = {s.test_id: s for s in selected_list}
        graph_node_ids: set[str] = set(changed_symbol_ids) | set(test_ids_set)
        for s in selected_list:
            graph_node_ids.update(s.path_nodes)

        graph_nodes: list[dict] = []
        changed_set = set(changed_symbol_ids)
        for nid in sorted(graph_node_ids):
            sym = symbols_by_id.get(nid)
            label = _format_symbol_label(nid, symbols_by_id)
            if nid in changed_set:
                category = "changed"
            elif nid in selected_by_id:
                category = selected_by_id[nid].selection_reason
            elif nid in test_ids_set:
                category = "pruned"
            else:
                category = "intermediate"
            sel_info = selected_by_id.get(nid)
            graph_nodes.append(
                {
                    "id": nid,
                    "label": label,
                    "file": sym.file if sym else nid.split("::")[0].replace("mod::", ""),
                    "kind": sym.kind if sym else "symbol",
                    "category": category,
                    "change_type": changed_symbol_types.get(
                        nid, sel_info.change_type if sel_info else ""
                    ),
                    "selection_reason": sel_info.selection_reason if sel_info else None,
                    "shortest_path": sel_info.shortest_path if sel_info else None,
                    "distance": sel_info.distance if sel_info else None,
                }
            )

        dedup_edges: dict[tuple[str, str, str], dict] = {}
        for e in traversed_edges:
            if e.src_id in graph_node_ids and (
                e.dst_id in graph_node_ids or e.dst_id.startswith("*::")
            ):
                key = (e.src_id, e.dst_id, e.edge_type)
                dedup_edges[key] = e.to_dict()

        return SelectionReport(
            base=base,
            head=head,
            total_tests=total_tests,
            selected_count=selected_count,
            skipped_count=len(skipped_tests),
            selection_pct=selection_pct,
            fallback_full_suite=diff.fallback_full_suite,
            fallback_reason=diff.fallback_reason,
            has_signature_change=diff.has_signature_change,
            bfs_depth_used=eff_static_depth,
            changed_symbols=[c.to_dict() for c in diff.changes],
            selected_tests=selected_list,
            skipped_tests=skipped_tests,
            graph_nodes=graph_nodes,
            graph_edges=list(dedup_edges.values()),
        )
    finally:
        if own_db:
            graph_db.close()
