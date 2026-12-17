"""Diff-scoped Python AST mutator with 5 deterministic mutation operators."""

from __future__ import annotations

import ast
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterator

from impactlens.diff import DiffAnalysis, analyze_git_diff
from impactlens.indexer import is_test_file

OPERATOR_COMPARE_FLIP = "compare_flip"
OPERATOR_BINOP_SWAP = "binop_swap"
OPERATOR_INT_OFF_BY_ONE = "int_off_by_one"
OPERATOR_BOOL_FLIP = "bool_flip"
OPERATOR_RETURN_NONE = "return_none"

ALL_OPERATORS = (
    OPERATOR_COMPARE_FLIP,
    OPERATOR_BINOP_SWAP,
    OPERATOR_INT_OFF_BY_ONE,
    OPERATOR_BOOL_FLIP,
    OPERATOR_RETURN_NONE,
)

COMPARE_MAP: dict[type[ast.cmpop], type[ast.cmpop]] = {
    ast.Eq: ast.NotEq,
    ast.NotEq: ast.Eq,
    ast.Lt: ast.LtE,
    ast.LtE: ast.Lt,
    ast.Gt: ast.GtE,
    ast.GtE: ast.Gt,
}

BINOP_MAP: dict[type[ast.operator], type[ast.operator]] = {
    ast.Add: ast.Sub,
    ast.Sub: ast.Add,
    ast.Mult: ast.FloorDiv,
    ast.FloorDiv: ast.Mult,
}


@dataclass(frozen=True)
class MutationSite:
    """Identifies one AST mutation site inside a source file."""

    site_index: int
    operator: str
    lineno: int
    description: str


@dataclass(frozen=True)
class Mutant:
    """Single isolated AST mutant generated for a source file."""

    id: str
    file: str
    operator: str
    lineno: int
    description: str
    original_source: str
    mutated_source: str

    def to_dict(self, include_sources: bool = False) -> dict:
        data = {
            "id": self.id,
            "file": self.file,
            "operator": self.operator,
            "lineno": self.lineno,
            "description": self.description,
        }
        if include_sources:
            data["original_source"] = self.original_source
            data["mutated_source"] = self.mutated_source
        return data


def _is_none_constant(node: ast.AST | None) -> bool:
    return isinstance(node, ast.Constant) and node.value is None


class _ScopedMutationVisitor(ast.NodeTransformer):
    """Collects or mutates diff-scoped AST sites while skipping annotations and decorators."""

    def __init__(
        self,
        diff_lines: set[int] | None,
        target_site_index: int | None = None,
    ) -> None:
        self.diff_lines = diff_lines
        self.target_site_index = target_site_index
        self.sites: list[MutationSite] = []
        self._counter = 0
        self._skip_depth = 0

    def _in_scope(self, node: ast.AST) -> bool:
        if self._skip_depth > 0:
            return False
        ln = getattr(node, "lineno", None)
        if ln is None:
            return False
        if self.diff_lines is not None and ln not in self.diff_lines:
            return False
        return True

    def _register(self, operator: str, lineno: int, description: str) -> bool:
        idx = self._counter
        self._counter += 1
        self.sites.append(
            MutationSite(
                site_index=idx,
                operator=operator,
                lineno=lineno,
                description=description,
            )
        )
        return self.target_site_index is not None and idx == self.target_site_index

    def _visit_skipped_field(self, value: ast.AST | list[ast.AST] | None) -> None:
        if value is None:
            return
        self._skip_depth += 1
        try:
            if isinstance(value, list):
                for item in value:
                    self.visit(item)
            else:
                self.visit(value)
        finally:
            self._skip_depth -= 1

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.AST:
        self._visit_skipped_field(node.decorator_list)
        self._visit_skipped_field(node.returns)
        for arg in (
            list(node.args.posonlyargs)
            + list(node.args.args)
            + list(node.args.kwonlyargs)
        ):
            self._visit_skipped_field(arg.annotation)
        if node.args.vararg:
            self._visit_skipped_field(node.args.vararg.annotation)
        if node.args.kwarg:
            self._visit_skipped_field(node.args.kwarg.annotation)
        node.body = [self.visit(stmt) for stmt in node.body]
        return node

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> ast.AST:
        self._visit_skipped_field(node.decorator_list)
        self._visit_skipped_field(node.returns)
        for arg in (
            list(node.args.posonlyargs)
            + list(node.args.args)
            + list(node.args.kwonlyargs)
        ):
            self._visit_skipped_field(arg.annotation)
        if node.args.vararg:
            self._visit_skipped_field(node.args.vararg.annotation)
        if node.args.kwarg:
            self._visit_skipped_field(node.args.kwarg.annotation)
        node.body = [self.visit(stmt) for stmt in node.body]
        return node

    def visit_ClassDef(self, node: ast.ClassDef) -> ast.AST:
        self._visit_skipped_field(node.decorator_list)
        node.body = [self.visit(stmt) for stmt in node.body]
        return node

    def visit_AnnAssign(self, node: ast.AnnAssign) -> ast.AST:
        self._visit_skipped_field(node.annotation)
        if node.value is not None:
            node.value = self.visit(node.value)
        return node

    def visit_Return(self, node: ast.Return) -> ast.AST:
        if node.value is not None:
            node.value = self.visit(node.value)
            if self._in_scope(node) and not _is_none_constant(node.value):
                if self._register(
                    OPERATOR_RETURN_NONE,
                    node.lineno,
                    f"L{node.lineno}: return <expr> -> return None",
                ):
                    node.value = ast.Constant(value=None)
        return node

    def visit_Compare(self, node: ast.Compare) -> ast.AST:
        node.left = self.visit(node.left)
        node.comparators = [self.visit(c) for c in node.comparators]
        if self._in_scope(node):
            new_ops: list[ast.cmpop] = []
            for op in node.ops:
                repl_cls = COMPARE_MAP.get(type(op))
                if repl_cls is not None and self._register(
                    OPERATOR_COMPARE_FLIP,
                    node.lineno,
                    f"L{node.lineno}: {type(op).__name__} -> {repl_cls.__name__}",
                ):
                    new_ops.append(repl_cls())
                else:
                    new_ops.append(op)
            node.ops = new_ops
        return node

    def visit_BinOp(self, node: ast.BinOp) -> ast.AST:
        node.left = self.visit(node.left)
        node.right = self.visit(node.right)
        if self._in_scope(node):
            repl_cls = BINOP_MAP.get(type(node.op))
            if repl_cls is not None and self._register(
                OPERATOR_BINOP_SWAP,
                node.lineno,
                f"L{node.lineno}: {type(node.op).__name__} -> {repl_cls.__name__}",
            ):
                node.op = repl_cls()
        return node

    def visit_Constant(self, node: ast.Constant) -> ast.AST:
        if not self._in_scope(node):
            return node
        if isinstance(node.value, bool):
            flipped = not node.value
            if self._register(
                OPERATOR_BOOL_FLIP,
                node.lineno,
                f"L{node.lineno}: {node.value} -> {flipped}",
            ):
                return ast.copy_location(ast.Constant(value=flipped), node)
        elif isinstance(node.value, int):
            new_val = node.value + 1
            if self._register(
                OPERATOR_INT_OFF_BY_ONE,
                node.lineno,
                f"L{node.lineno}: {node.value} -> {new_val}",
            ):
                return ast.copy_location(ast.Constant(value=new_val), node)
        return node


def _select_diverse_sites(
    sites: list[MutationSite],
    max_mutants: int,
) -> list[MutationSite]:
    """Select up to max_mutants sites round-robin across the 5 operator categories."""
    if max_mutants <= 0:
        return []
    if len(sites) <= max_mutants:
        return sorted(sites, key=lambda s: (s.lineno, s.site_index))
    buckets: dict[str, list[MutationSite]] = {op: [] for op in ALL_OPERATORS}
    for s in sorted(sites, key=lambda s: (s.lineno, s.site_index)):
        buckets.setdefault(s.operator, []).append(s)

    selected: list[MutationSite] = []
    idx_by_op = {op: 0 for op in ALL_OPERATORS}
    while len(selected) < max_mutants:
        progressed = False
        for op in ALL_OPERATORS:
            b = buckets.get(op, [])
            pos = idx_by_op[op]
            if pos < len(b):
                selected.append(b[pos])
                idx_by_op[op] = pos + 1
                progressed = True
                if len(selected) >= max_mutants:
                    break
        if not progressed:
            break
    return selected


def generate_mutants_for_source(
    file_path: str,
    source: str,
    diff_lines: set[int] | None = None,
    max_mutants: int = 8,
) -> list[Mutant]:
    """Generate isolated AST mutants for a single Python source string."""
    try:
        discovery_tree = ast.parse(source, filename=file_path)
    except SyntaxError:
        return []

    collector = _ScopedMutationVisitor(diff_lines=diff_lines, target_site_index=None)
    collector.visit(discovery_tree)
    chosen_sites = _select_diverse_sites(collector.sites, max_mutants=max_mutants)

    mutants: list[Mutant] = []
    for idx, site in enumerate(chosen_sites, start=1):
        # Re-parse cleanly per mutant so every mutant has exactly one isolated bug
        fresh_tree = ast.parse(source, filename=file_path)
        transformer = _ScopedMutationVisitor(
            diff_lines=diff_lines, target_site_index=site.site_index
        )
        mutated_tree = transformer.visit(fresh_tree)
        ast.fix_missing_locations(mutated_tree)
        mutated_source = ast.unparse(mutated_tree)
        if mutated_source == source:
            continue
        mutants.append(
            Mutant(
                id=f"{Path(file_path).stem}#{idx}:{site.operator}:L{site.lineno}",
                file=file_path,
                operator=site.operator,
                lineno=site.lineno,
                description=site.description,
                original_source=source,
                mutated_source=mutated_source,
            )
        )
    return mutants


def generate_mutants_for_diff(
    repo_root: Path | str = ".",
    base: str = "HEAD~1",
    head: str = "HEAD",
    max_mutants: int = 8,
    diff_analysis: DiffAnalysis | None = None,
    include_tests: bool = False,
) -> list[Mutant]:
    """Generate up to max_mutants diff-scoped AST mutants across changed Python files."""
    root = Path(repo_root).resolve()
    diff = diff_analysis or analyze_git_diff(root, base=base, head=head)

    all_candidates: list[Mutant] = []
    for rel_path, lines in sorted(diff.changed_lines_by_file.items()):
        if not rel_path.endswith(".py") or not lines:
            continue
        if not include_tests and (is_test_file(rel_path) or Path(rel_path).name == "conftest.py"):
            continue
        fpath = root / rel_path
        if not fpath.is_file():
            continue
        source = fpath.read_text(encoding="utf-8", errors="replace")
        # Gather more than max_mutants per file first, then balance globally across files/operators
        file_mutants = generate_mutants_for_source(
            file_path=rel_path,
            source=source,
            diff_lines=lines,
            max_mutants=max_mutants,
        )
        all_candidates.extend(file_mutants)

    if len(all_candidates) <= max_mutants:
        return all_candidates

    # Balance across operators globally up to max_mutants
    buckets: dict[str, list[Mutant]] = {op: [] for op in ALL_OPERATORS}
    for m in all_candidates:
        buckets.setdefault(m.operator, []).append(m)

    selected: list[Mutant] = []
    idx_by_op = {op: 0 for op in ALL_OPERATORS}
    while len(selected) < max_mutants:
        progressed = False
        for op in ALL_OPERATORS:
            b = buckets.get(op, [])
            pos = idx_by_op[op]
            if pos < len(b):
                selected.append(b[pos])
                idx_by_op[op] = pos + 1
                progressed = True
                if len(selected) >= max_mutants:
                    break
        if not progressed:
            break
    return selected


@contextmanager
def apply_mutant_temporarily(repo_root: Path | str, mutant: Mutant) -> Iterator[Path]:
    """Context manager that writes a mutant to disk and guarantees original bytes restoration."""
    root = Path(repo_root).resolve()
    target = root / mutant.file
    original_bytes = target.read_bytes()
    try:
        target.write_text(mutant.mutated_source, encoding="utf-8")
        yield target
    finally:
        target.write_bytes(original_bytes)
