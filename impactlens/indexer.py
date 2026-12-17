"""Static Python AST indexer with SHA-256 file caching for ImpactLens."""

from __future__ import annotations

import ast
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import time
from typing import Optional

from impactlens.db import EdgeRecord, GraphDB, SymbolRecord

SKIP_DIRS = {
    ".venv",
    "venv",
    "env",
    "site-packages",
    "__pycache__",
    ".git",
    "node_modules",
    ".next",
    ".impactlens",
    "dist",
    "build",
    ".tox",
    ".eggs",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
}

PYTHON_BUILTINS = {
    "abs", "all", "any", "ascii", "bin", "bool", "breakpoint", "bytearray",
    "bytes", "callable", "chr", "classmethod", "compile", "complex", "delattr",
    "dict", "dir", "divmod", "enumerate", "eval", "exec", "filter", "float",
    "format", "frozenset", "getattr", "globals", "hasattr", "hash", "help",
    "hex", "id", "input", "int", "isinstance", "issubclass", "iter", "len",
    "list", "locals", "map", "max", "memoryview", "min", "next", "object",
    "oct", "open", "ord", "pow", "print", "property", "range", "repr",
    "reversed", "round", "set", "setattr", "slice", "sorted", "staticmethod",
    "str", "sum", "super", "tuple", "type", "vars", "zip", "__import__",
    "Exception", "ValueError", "TypeError", "KeyError", "IndexError",
    "RuntimeError", "AttributeError", "ImportError", "FileNotFoundError",
    "OSError", "AssertionError", "NotImplementedError", "StopIteration",
}

STDLIB_AND_THIRD_PARTY_MODULES = {
    "os", "sys", "re", "json", "ast", "math", "time", "datetime", "pathlib",
    "subprocess", "sqlite3", "duckdb", "pytest", "unittest", "logging",
    "hashlib", "collections", "itertools", "functools", "typing", "shutil",
    "tempfile", "argparse", "dataclasses", "enum", "abc", "contextlib",
    "io", "copy", "inspect", "traceback", "textwrap", "urllib", "http",
    "httpx", "fastapi", "uvicorn", "pydantic", "coverage", "xml", "csv",
    "asyncio", "concurrent", "threading", "multiprocessing", "socket",
    "ssl", "uuid", "random", "secrets", "statistics", "warnings", "weakref",
    "operator", "string", "struct", "zlib", "gzip", "tarfile", "zipfile",
    "platform", "signal", "glob", "fnmatch", "importlib", "pkgutil", "types",
}

NOISY_CONTAINER_METHODS = {
    "append", "extend", "insert", "pop", "remove", "clear", "copy", "count",
    "index", "sort", "reverse", "get", "items", "keys", "values", "update",
    "setdefault", "popitem", "add", "discard", "union", "intersection",
    "difference", "strip", "lstrip", "rstrip", "split", "rsplit", "splitlines",
    "join", "replace", "lower", "upper", "title", "capitalize", "casefold",
    "startswith", "endswith", "find", "rfind", "encode", "decode", "format",
    "isdigit", "isalpha", "isalnum", "isspace", "zfill", "read", "readline",
    "readlines", "write", "writelines", "close", "flush", "seek", "tell",
    "match", "search", "sub", "findall", "finditer", "group", "groups",
    "execute", "executemany", "fetchone", "fetchall", "fetchmany", "commit",
    "rollback", "info", "debug", "warning", "error", "critical", "exception",
    "raises", "warns", "mark", "fixture", "parametrize", "usefixtures",
    "skip", "xfail", "monkeypatch", "setattr", "delattr", "setenv", "delenv",
    "mkdir", "exists", "is_file", "is_dir", "resolve", "relative_to", "glob",
    "rglob", "unlink", "read_text", "write_text", "read_bytes", "write_bytes",
    "model_dump", "dict", "json", "parse_obj", "appendleft", "popleft",
    "now", "isoformat", "strftime", "total_seconds", "dumps", "loads", "dump",
    "load", "hexdigest", "digest", "hexdigest", "isoformat", "encode",
}

FIXTURE_SKIP_PARAMS = {
    "self", "cls", "request", "tmp_path", "tmp_path_factory", "tmpdir",
    "tmpdir_factory", "monkeypatch", "capsys", "capfd", "capsysbinary",
    "capfdbinary", "caplog", "recwarn", "pytestconfig", "cache", "doctest_namespace",
    "record_property", "record_testsuite_property", "record_xml_attribute",
}


@dataclass
class IndexStats:
    """Summary metrics from an indexing pass."""

    files_total: int
    files_indexed: int
    files_skipped_cached: int
    files_pruned: int
    symbols_indexed: int
    edges_indexed: int
    duration_ms: float
    warnings: list[str]

    def to_dict(self) -> dict:
        return {
            "files_total": self.files_total,
            "files_indexed": self.files_indexed,
            "files_skipped_cached": self.files_skipped_cached,
            "files_pruned": self.files_pruned,
            "symbols_indexed": self.symbols_indexed,
            "edges_indexed": self.edges_indexed,
            "duration_ms": round(self.duration_ms, 2),
            "warnings": self.warnings,
        }


def compute_sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def compute_body_hash(node: ast.AST) -> str:
    """Compute deterministic structural hash for an AST node body."""
    body = getattr(node, "body", None)
    if body is None:
        return compute_sha256_bytes(ast.dump(node, include_attributes=False).encode("utf-8"))
    dumped = "|".join(ast.dump(stmt, include_attributes=False) for stmt in body)
    return compute_sha256_bytes(dumped.encode("utf-8"))


def is_test_file(rel_path: str) -> bool:
    p = Path(rel_path)
    name = p.name
    if name in ("conftest.py", "__init__.py"):
        return False
    if name.startswith("test_") or name.endswith("_test.py"):
        return True
    parts = set(p.parts[:-1])
    return "tests" in parts or "test" in parts


def _decorator_name(dec: ast.AST) -> str:
    target = dec.func if isinstance(dec, ast.Call) else dec
    parts: list[str] = []
    while isinstance(target, ast.Attribute):
        parts.append(target.attr)
        target = target.value
    if isinstance(target, ast.Name):
        parts.append(target.id)
    return ".".join(reversed(parts))


def _is_fixture_decorator(dec: ast.AST) -> bool:
    name = _decorator_name(dec)
    return name == "fixture" or name.endswith(".fixture")


def _extract_usefixtures(dec: ast.AST) -> list[str]:
    if not isinstance(dec, ast.Call):
        return []
    name = _decorator_name(dec)
    if not (name == "usefixtures" or name.endswith(".usefixtures")):
        return []
    fixtures: list[str] = []
    for arg in dec.args:
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
            fixtures.append(arg.value)
    return fixtures


def _attr_chain(node: ast.AST) -> list[str] | None:
    parts: list[str] = []
    cur = node
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        parts.append(cur.id)
        return list(reversed(parts))
    return None


def _expr_name(node: ast.AST) -> str | None:
    chain = _attr_chain(node)
    if chain:
        return ".".join(chain)
    return None


def discover_python_files(repo_root: Path) -> list[Path]:
    """Walk *.py files under repo_root while skipping virtualenvs and build caches."""
    discovered: list[Path] = []
    for root, dirs, files in os.walk(repo_root):
        dirs[:] = sorted(
            d for d in dirs if d not in SKIP_DIRS and not d.endswith(".egg-info")
        )
        for fname in sorted(files):
            if fname.endswith(".py"):
                discovered.append(Path(root) / fname)
    return discovered


def build_module_map(repo_root: Path, py_files: list[Path]) -> dict[str, str]:
    """Map dotted Python module names to repo-relative POSIX file paths."""
    module_map: dict[str, str] = {}
    for fpath in py_files:
        rel = fpath.relative_to(repo_root).as_posix()
        parts = Path(rel).parts
        # Support both root-level packages and src/ layout
        candidate_part_lists = [parts]
        if len(parts) > 1 and parts[0] == "src":
            candidate_part_lists.append(parts[1:])

        for p_list in candidate_part_lists:
            if not p_list:
                continue
            if p_list[-1] == "__init__.py":
                mod_parts = p_list[:-1]
            else:
                mod_parts = (*p_list[:-1], Path(p_list[-1]).stem)
            if mod_parts:
                mod_name = ".".join(mod_parts)
                module_map.setdefault(mod_name, rel)
    return module_map


@dataclass
class _ParsedFileResult:
    symbols: list[SymbolRecord]
    edges: list[EdgeRecord]
    fixture_defs: dict[str, str]  # fixture_name -> symbol_id
    fixture_refs: list[tuple[str, str]]  # (consumer_id, fixture_name)


class _FileASTExtractor:
    """Extracts symbols, imports, inheritance, calls, and fixture links for one file."""

    def __init__(
        self,
        rel_path: str,
        source: str,
        file_sha256: str,
        module_map: dict[str, str],
        repo_symbol_ids_by_file: dict[str, set[str]],
    ) -> None:
        self.rel_path = rel_path
        self.source = source
        self.file_sha256 = file_sha256
        self.module_map = module_map
        self.repo_symbol_ids_by_file = repo_symbol_ids_by_file
        self.test_file = is_test_file(rel_path)

        self.module_id = f"mod::{rel_path}"
        self.symbols: list[SymbolRecord] = []
        self.edges: list[EdgeRecord] = []

        # Local symbol registry for intra-file resolution
        self.top_level_symbols: dict[str, str] = {}  # name -> symbol_id
        self.class_methods: dict[str, dict[str, str]] = {}  # class_id -> {method_name: symbol_id}
        self.class_bases: dict[str, list[str]] = {}  # class_id -> [base_id or base_name]

        # Import mappings
        self.imported_modules: dict[str, str] = {}  # local_alias -> target_rel_path
        self.imported_symbols: dict[str, str] = {}  # local_alias -> target_symbol_id
        self.imported_external: set[str] = set()  # external/stdlib aliases

        # Fixtures
        self.fixture_defs: dict[str, str] = {}
        self.fixture_refs: list[tuple[str, str]] = []

    def parse(self) -> _ParsedFileResult:
        tree = ast.parse(self.source, filename=self.rel_path)
        line_count = max(1, len(self.source.splitlines()))
        self.symbols.append(
            SymbolRecord(
                id=self.module_id,
                file=self.rel_path,
                name=Path(self.rel_path).stem,
                kind="module",
                start_line=1,
                end_line=line_count,
                body_hash=self.file_sha256,
            )
        )

        # Pass 1: collect imports and top-level / class / method symbols
        self._collect_imports(tree)
        self._collect_definitions(tree.body, class_stack=[])

        # Pass 2: collect inheritance, calls, and fixture dependencies
        self._collect_edges(tree)

        return _ParsedFileResult(
            symbols=self.symbols,
            edges=self.edges,
            fixture_defs=self.fixture_defs,
            fixture_refs=self.fixture_refs,
        )

    def _current_package_parts(self) -> list[str]:
        parts = list(Path(self.rel_path).parts[:-1])
        if parts and parts[0] == "src":
            parts = parts[1:]
        return parts

    def _resolve_relative_module(self, level: int, module: str | None) -> str | None:
        pkg_parts = self._current_package_parts()
        if level > 0:
            up = level - 1
            if up > len(pkg_parts):
                return None
            base_parts = pkg_parts[: len(pkg_parts) - up]
            if module:
                base_parts.extend(module.split("."))
            return ".".join(base_parts)
        return module

    def _collect_imports(self, tree: ast.Module) -> None:
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    full_name = alias.name
                    local_name = alias.asname or full_name.split(".")[0]
                    matched_path = self.module_map.get(full_name)
                    if matched_path:
                        self.imported_modules[local_name] = matched_path
                        # Also allow dotted attribute chain e.g. pkg.mod.fn()
                        if alias.asname is None:
                            self.imported_modules[full_name] = matched_path
                        self.edges.append(
                            EdgeRecord(
                                src_id=self.module_id,
                                dst_id=f"mod::{matched_path}",
                                edge_type="import",
                                source="static",
                            )
                        )
                    else:
                        top_pkg = full_name.split(".")[0]
                        if top_pkg in STDLIB_AND_THIRD_PARTY_MODULES:
                            self.imported_external.add(local_name)
            elif isinstance(node, ast.ImportFrom):
                resolved_mod = self._resolve_relative_module(node.level, node.module)
                if not resolved_mod:
                    continue
                target_path = self.module_map.get(resolved_mod)
                if target_path:
                    self.edges.append(
                        EdgeRecord(
                            src_id=self.module_id,
                            dst_id=f"mod::{target_path}",
                            edge_type="import",
                            source="static",
                        )
                    )
                    for alias in node.names:
                        if alias.name == "*":
                            continue
                        local_name = alias.asname or alias.name
                        submod_name = f"{resolved_mod}.{alias.name}"
                        if submod_name in self.module_map:
                            sub_path = self.module_map[submod_name]
                            self.imported_modules[local_name] = sub_path
                            self.edges.append(
                                EdgeRecord(
                                    src_id=self.module_id,
                                    dst_id=f"mod::{sub_path}",
                                    edge_type="import",
                                    source="static",
                                )
                            )
                        else:
                            sym_id = f"{target_path}::{alias.name}"
                            self.imported_symbols[local_name] = sym_id
                            self.edges.append(
                                EdgeRecord(
                                    src_id=self.module_id,
                                    dst_id=sym_id,
                                    edge_type="import",
                                    source="static",
                                )
                            )
                else:
                    top_pkg = resolved_mod.split(".")[0]
                    if top_pkg in STDLIB_AND_THIRD_PARTY_MODULES:
                        for alias in node.names:
                            local_name = alias.asname or alias.name
                            self.imported_external.add(local_name)

    def _collect_definitions(self, stmts: list[ast.stmt], class_stack: list[str]) -> None:
        for stmt in stmts:
            if isinstance(stmt, ast.ClassDef):
                qual = "::".join(class_stack + [stmt.name])
                class_id = f"{self.rel_path}::{qual}"
                self.symbols.append(
                    SymbolRecord(
                        id=class_id,
                        file=self.rel_path,
                        name=stmt.name,
                        kind="class",
                        start_line=stmt.lineno,
                        end_line=stmt.end_lineno or stmt.lineno,
                        body_hash=compute_body_hash(stmt),
                    )
                )
                if not class_stack:
                    self.top_level_symbols[stmt.name] = class_id
                self.class_methods.setdefault(class_id, {})
                self._collect_definitions(stmt.body, class_stack + [stmt.name])
            elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                is_fixture = any(_is_fixture_decorator(d) for d in stmt.decorator_list)
                is_test = (
                    self.test_file
                    and not is_fixture
                    and stmt.name.startswith("test_")
                    and (not class_stack or class_stack[-1].startswith("Test"))
                )
                kind = "test" if is_test else "function"
                if class_stack:
                    qual = "::".join(class_stack + [stmt.name])
                    sym_id = f"{self.rel_path}::{qual}"
                    parent_class_id = f"{self.rel_path}::{'::'.join(class_stack)}"
                    self.class_methods.setdefault(parent_class_id, {})[stmt.name] = sym_id
                else:
                    sym_id = f"{self.rel_path}::{stmt.name}"
                    self.top_level_symbols[stmt.name] = sym_id

                self.symbols.append(
                    SymbolRecord(
                        id=sym_id,
                        file=self.rel_path,
                        name=stmt.name,
                        kind=kind,
                        start_line=stmt.lineno,
                        end_line=stmt.end_lineno or stmt.lineno,
                        body_hash=compute_body_hash(stmt),
                    )
                )
                if is_fixture:
                    self.fixture_defs[stmt.name] = sym_id

                if is_test or is_fixture:
                    params = (
                        list(stmt.args.posonlyargs)
                        + list(stmt.args.args)
                        + list(stmt.args.kwonlyargs)
                    )
                    for p in params:
                        if p.arg not in FIXTURE_SKIP_PARAMS:
                            self.fixture_refs.append((sym_id, p.arg))
                    for dec in stmt.decorator_list:
                        for fname in _extract_usefixtures(dec):
                            self.fixture_refs.append((sym_id, fname))

    def _collect_edges(self, tree: ast.Module) -> None:
        # Walk module body with scope tracking
        self._walk_stmts(tree.body, class_stack=[], enclosing_id=self.module_id, local_types={})

    def _resolve_symbol_expr(self, expr: ast.AST) -> str | None:
        chain = _attr_chain(expr)
        if not chain:
            return None
        if len(chain) == 1:
            name = chain[0]
            if name in self.top_level_symbols:
                return self.top_level_symbols[name]
            if name in self.imported_symbols:
                return self.imported_symbols[name]
            return None
        # Dotted e.g. mod.Class or pkg.mod.Class
        for split_idx in range(len(chain) - 1, 0, -1):
            mod_key = ".".join(chain[:split_idx])
            if mod_key in self.imported_modules:
                target_path = self.imported_modules[mod_key]
                rest = "::".join(chain[split_idx:])
                return f"{target_path}::{rest}"
        return None

    def _walk_stmts(
        self,
        stmts: list[ast.stmt],
        class_stack: list[str],
        enclosing_id: str,
        local_types: dict[str, str],
    ) -> None:
        for stmt in stmts:
            if isinstance(stmt, ast.ClassDef):
                qual = "::".join(class_stack + [stmt.name])
                class_id = f"{self.rel_path}::{qual}"
                bases_for_class: list[str] = []
                for base in stmt.bases:
                    resolved = self._resolve_symbol_expr(base)
                    if resolved:
                        bases_for_class.append(resolved)
                        self.edges.append(
                            EdgeRecord(
                                src_id=class_id,
                                dst_id=resolved,
                                edge_type="inherit",
                                source="static",
                            )
                        )
                    else:
                        bname = _expr_name(base)
                        if bname:
                            short = bname.split(".")[-1]
                            if short not in PYTHON_BUILTINS and short not in {"BaseModel", "Protocol", "Generic", "Enum", "IntEnum", "StrEnum", "NodeTransformer", "NodeVisitor"}:
                                bases_for_class.append(f"*::{short}")
                                self.edges.append(
                                    EdgeRecord(
                                        src_id=class_id,
                                        dst_id=f"*::{short}",
                                        edge_type="inherit",
                                        source="static",
                                    )
                                )
                self.class_bases[class_id] = bases_for_class
                self._walk_stmts(stmt.body, class_stack + [stmt.name], class_id, {})
            elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                qual = "::".join(class_stack + [stmt.name])
                fn_id = f"{self.rel_path}::{qual}"
                fn_types: dict[str, str] = {}
                for arg in (
                    list(stmt.args.posonlyargs)
                    + list(stmt.args.args)
                    + list(stmt.args.kwonlyargs)
                ):
                    if arg.annotation is not None:
                        resolved = self._resolve_symbol_expr(arg.annotation)
                        if resolved:
                            fn_types[arg.arg] = resolved
                # Also extract calls in decorators/defaults attributed to enclosing scope
                for dec in stmt.decorator_list:
                    self._scan_expr_calls(dec, class_stack, enclosing_id, local_types)
                self._walk_stmts(stmt.body, class_stack, fn_id, fn_types)
            else:
                # Track simple local constructor bindings: x = MyClass(...) or x: MyClass = ...
                if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
                    if isinstance(stmt.value, ast.Call):
                        resolved = self._resolve_symbol_expr(stmt.value.func)
                        if resolved:
                            local_types[stmt.targets[0].id] = resolved
                elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                    resolved = self._resolve_symbol_expr(stmt.annotation)
                    if resolved:
                        local_types[stmt.target.id] = resolved

                self._scan_stmt_calls(stmt, class_stack, enclosing_id, local_types)

    def _scan_stmt_calls(
        self,
        stmt: ast.stmt,
        class_stack: list[str],
        enclosing_id: str,
        local_types: dict[str, str],
    ) -> None:
        # Walk AST subtree WITHOUT crossing into nested ClassDef / FunctionDef
        queue: list[ast.AST] = [stmt]
        while queue:
            node = queue.pop()
            if isinstance(node, ast.Call):
                self._record_call(node, class_stack, enclosing_id, local_types)
            for child in ast.iter_child_nodes(node):
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    if child is not stmt:
                        continue
                queue.append(child)

    def _scan_expr_calls(
        self,
        expr: ast.AST,
        class_stack: list[str],
        enclosing_id: str,
        local_types: dict[str, str],
    ) -> None:
        for node in ast.walk(expr):
            if isinstance(node, ast.Call):
                self._record_call(node, class_stack, enclosing_id, local_types)

    def _record_call(
        self,
        call: ast.Call,
        class_stack: list[str],
        enclosing_id: str,
        local_types: dict[str, str],
    ) -> None:
        func = call.func
        if isinstance(func, ast.Name):
            fname = func.id
            if fname in PYTHON_BUILTINS or fname in self.imported_external:
                return
            if fname in self.top_level_symbols:
                target = self.top_level_symbols[fname]
            elif fname in self.imported_symbols:
                target = self.imported_symbols[fname]
            else:
                target = f"*::{fname}"
            if target != enclosing_id:
                self.edges.append(
                    EdgeRecord(
                        src_id=enclosing_id,
                        dst_id=target,
                        edge_type="call",
                        source="static",
                    )
                )
            return

        if isinstance(func, ast.Attribute):
            method = func.attr
            # Case 1: super().method()
            if (
                isinstance(func.value, ast.Call)
                and isinstance(func.value.func, ast.Name)
                and func.value.func.id == "super"
                and class_stack
            ):
                cur_class = f"{self.rel_path}::{'::'.join(class_stack)}"
                bases = self.class_bases.get(cur_class, [])
                if bases:
                    for b in bases:
                        target = f"*::{method}" if b.startswith("*::") else f"{b}::{method}"
                        self.edges.append(
                            EdgeRecord(
                                src_id=enclosing_id,
                                dst_id=target,
                                edge_type="call",
                                source="static",
                            )
                        )
                    return

            chain = _attr_chain(func)
            if not chain:
                if method not in NOISY_CONTAINER_METHODS and not method.startswith("__"):
                    self.edges.append(
                        EdgeRecord(
                            src_id=enclosing_id,
                            dst_id=f"*::{method}",
                            edge_type="call",
                            source="static",
                        )
                    )
                return

            # Case 2: self.method() or cls.method() inside class
            if len(chain) == 2 and chain[0] in ("self", "cls") and class_stack:
                cur_class = f"{self.rel_path}::{'::'.join(class_stack)}"
                methods_map = self.class_methods.get(cur_class, {})
                if method in methods_map:
                    target = methods_map[method]
                else:
                    # Check resolved same-file base classes
                    resolved_base_target: str | None = None
                    for b in self.class_bases.get(cur_class, []):
                        if b in self.class_methods and method in self.class_methods[b]:
                            resolved_base_target = self.class_methods[b][method]
                            break
                        if not b.startswith("*::"):
                            resolved_base_target = f"{b}::{method}"
                            break
                    target = resolved_base_target or f"{cur_class}::{method}"
                if target != enclosing_id:
                    self.edges.append(
                        EdgeRecord(
                            src_id=enclosing_id,
                            dst_id=target,
                            edge_type="call",
                            source="static",
                        )
                    )
                return

            # Case 3: Imported external module call e.g. os.path.join(), pytest.raises()
            if chain[0] in self.imported_external or chain[0] in STDLIB_AND_THIRD_PARTY_MODULES:
                return

            # Case 4: Imported internal module call e.g. diff.parse_diff() or impactlens.diff.parse_diff()
            for split_idx in range(len(chain) - 1, 0, -1):
                mod_key = ".".join(chain[:split_idx])
                if mod_key in self.imported_modules:
                    target_path = self.imported_modules[mod_key]
                    rest = "::".join(chain[split_idx:])
                    target = f"{target_path}::{rest}"
                    if target != enclosing_id:
                        self.edges.append(
                            EdgeRecord(
                                src_id=enclosing_id,
                                dst_id=target,
                                edge_type="call",
                                source="static",
                            )
                        )
                    return

            # Case 5: Imported class staticmethod/method or local typed variable x.method()
            if chain[0] in self.imported_symbols:
                base_sym = self.imported_symbols[chain[0]]
                target = f"{base_sym}::{'::'.join(chain[1:])}"
                self.edges.append(
                    EdgeRecord(
                        src_id=enclosing_id,
                        dst_id=target,
                        edge_type="call",
                        source="static",
                    )
                )
                return

            if len(chain) == 2 and chain[0] in local_types:
                cls_id = local_types[chain[0]]
                target = f"{cls_id}::{method}"
                if target != enclosing_id:
                    self.edges.append(
                        EdgeRecord(
                            src_id=enclosing_id,
                            dst_id=target,
                            edge_type="call",
                            source="static",
                        )
                    )
                return

            if len(chain) == 2 and chain[0] in self.top_level_symbols:
                cls_id = self.top_level_symbols[chain[0]]
                target = f"{cls_id}::{method}"
                if target != enclosing_id:
                    self.edges.append(
                        EdgeRecord(
                            src_id=enclosing_id,
                            dst_id=target,
                            edge_type="call",
                            source="static",
                        )
                    )
                return

            # Case 6: Dynamic receiver fallback -> *::<method>
            if method not in NOISY_CONTAINER_METHODS and not method.startswith("__"):
                self.edges.append(
                    EdgeRecord(
                        src_id=enclosing_id,
                        dst_id=f"*::{method}",
                        edge_type="call",
                        source="static",
                    )
                )


def _scan_fixture_defs_only(rel_path: str, source: str) -> dict[str, str]:
    """Quickly scan a cached file (such as conftest.py) for @pytest.fixture symbols."""
    try:
        tree = ast.parse(source, filename=rel_path)
    except SyntaxError:
        return {}
    fixtures: dict[str, str] = {}
    for stmt in tree.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if any(_is_fixture_decorator(d) for d in stmt.decorator_list):
                fixtures[stmt.name] = f"{rel_path}::{stmt.name}"
    return fixtures


def _resolve_fixture_target(
    consumer_id: str,
    fixture_name: str,
    fixture_defs_by_file: dict[str, dict[str, str]],
) -> str | None:
    consumer_file = consumer_id.split("::", 1)[0]
    # 1. Same file fixture
    if fixture_name in fixture_defs_by_file.get(consumer_file, {}):
        return fixture_defs_by_file[consumer_file][fixture_name]

    # 2. Nearest ancestor conftest.py
    cur_dir = Path(consumer_file).parent
    while True:
        conftest_rel = (cur_dir / "conftest.py").as_posix() if str(cur_dir) != "." else "conftest.py"
        if fixture_name in fixture_defs_by_file.get(conftest_rel, {}):
            return fixture_defs_by_file[conftest_rel][fixture_name]
        if str(cur_dir) == "." or str(cur_dir) == "":
            break
        cur_dir = cur_dir.parent

    # 3. Unambiguous repo-wide fixture
    matches = [
        sym_id
        for fdict in fixture_defs_by_file.values()
        if (sym_id := fdict.get(fixture_name)) is not None
    ]
    if len(matches) == 1:
        return matches[0]
    return None


def index_repo(
    repo_root: Path | str = ".",
    db: GraphDB | None = None,
    force: bool = False,
) -> IndexStats:
    """Index all Python files in repo_root into DuckDB using SHA-256 caching."""
    t0 = time.perf_counter()
    root = Path(repo_root).resolve()
    own_db = db is None
    graph_db = db or GraphDB(root)

    warnings: list[str] = []
    try:
        py_files = discover_python_files(root)
        module_map = build_module_map(root, py_files)
        cached_hashes = {} if force else graph_db.get_file_hashes()

        disk_rels: set[str] = set()
        file_bytes_map: dict[str, bytes] = {}
        file_sha_map: dict[str, str] = {}
        for fpath in py_files:
            rel = fpath.relative_to(root).as_posix()
            disk_rels.add(rel)
            raw = fpath.read_bytes()
            file_bytes_map[rel] = raw
            file_sha_map[rel] = compute_sha256_bytes(raw)

        # Prune deleted files
        files_pruned = 0
        for cached_rel in list(cached_hashes.keys()):
            if cached_rel not in disk_rels:
                graph_db.delete_file_data(cached_rel)
                files_pruned += 1

        # Determine changed files; if a conftest.py changed, re-index tests under its directory
        changed_rels: set[str] = {
            rel for rel in disk_rels if cached_hashes.get(rel) != file_sha_map[rel]
        }
        changed_conftest_dirs = [
            Path(rel).parent for rel in changed_rels if Path(rel).name == "conftest.py"
        ]
        if changed_conftest_dirs:
            for rel in disk_rels:
                if is_test_file(rel):
                    rel_parent = Path(rel).parent
                    for cdir in changed_conftest_dirs:
                        if str(cdir) == "." or rel_parent == cdir or cdir in rel_parent.parents:
                            changed_rels.add(rel)

        files_skipped = len(disk_rels) - len(changed_rels)
        files_indexed = 0
        total_symbols = 0
        total_edges = 0

        fixture_defs_by_file: dict[str, dict[str, str]] = {}
        pending_fixture_refs: list[tuple[str, str]] = []

        # Ensure fixture definitions from cached conftest/test files are known for newly added tests
        need_fixture_scan = any(
            is_test_file(r) or Path(r).name == "conftest.py" for r in changed_rels
        )
        if need_fixture_scan:
            for rel in disk_rels:
                if rel not in changed_rels and (
                    Path(rel).name == "conftest.py" or is_test_file(rel)
                ):
                    try:
                        src = file_bytes_map[rel].decode("utf-8", errors="replace")
                        fdefs = _scan_fixture_defs_only(rel, src)
                        if fdefs:
                            fixture_defs_by_file[rel] = fdefs
                    except Exception:
                        pass

        repo_symbol_ids_by_file: dict[str, set[str]] = {}
        for rel in sorted(changed_rels):
            try:
                source = file_bytes_map[rel].decode("utf-8", errors="replace")
                extractor = _FileASTExtractor(
                    rel_path=rel,
                    source=source,
                    file_sha256=file_sha_map[rel],
                    module_map=module_map,
                    repo_symbol_ids_by_file=repo_symbol_ids_by_file,
                )
                parsed = extractor.parse()
            except SyntaxError as exc:
                warnings.append(f"SyntaxError in {rel}:{exc.lineno}: {exc.msg}")
                continue

            graph_db.replace_file_static_data(
                file_path=rel,
                sha256=file_sha_map[rel],
                symbols=parsed.symbols,
                static_edges=parsed.edges,
            )
            if parsed.fixture_defs:
                fixture_defs_by_file[rel] = parsed.fixture_defs
            pending_fixture_refs.extend(parsed.fixture_refs)
            files_indexed += 1
            total_symbols += len(parsed.symbols)
            total_edges += len(parsed.edges)

        # Resolve fixture edges from parsed files
        fixture_edges: list[EdgeRecord] = []
        for consumer_id, fixture_name in pending_fixture_refs:
            target_fixture = _resolve_fixture_target(
                consumer_id, fixture_name, fixture_defs_by_file
            )
            if target_fixture and target_fixture != consumer_id:
                fixture_edges.append(
                    EdgeRecord(
                        src_id=consumer_id,
                        dst_id=target_fixture,
                        edge_type="fixture",
                        source="static",
                    )
                )
        if fixture_edges:
            total_edges += graph_db.upsert_edges(fixture_edges)

        duration_ms = (time.perf_counter() - t0) * 1000.0
        return IndexStats(
            files_total=len(disk_rels),
            files_indexed=files_indexed,
            files_skipped_cached=files_skipped,
            files_pruned=files_pruned,
            symbols_indexed=total_symbols,
            edges_indexed=total_edges,
            duration_ms=duration_ms,
            warnings=warnings,
        )
    finally:
        if own_db:
            graph_db.close()
