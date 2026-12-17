"""Git diff parser, AST change classifier, and full-suite fallback analyzer."""

from __future__ import annotations

import ast
from dataclasses import asdict, dataclass, field
from pathlib import Path
import re
import subprocess
from typing import Optional

from impactlens.indexer import is_test_file

CRITICAL_CONFIG_FILENAMES = {
    "conftest.py",
    "pyproject.toml",
    "setup.cfg",
    "setup.py",
    "requirements.txt",
    "pytest.ini",
    "tox.ini",
}

HUNK_HEADER_RE = re.compile(
    r"^@@ -(?P<old_start>\d+)(?:,(?P<old_count>\d+))? \+(?P<new_start>\d+)(?:,(?P<new_count>\d+))? @@"
)


@dataclass(frozen=True)
class DiffHunk:
    """Single unified diff hunk."""

    old_start: int
    old_count: int
    new_start: int
    new_count: int
    removed_lines: tuple[str, ...] = ()
    added_lines: tuple[str, ...] = ()

    @property
    def old_range(self) -> tuple[int, int] | None:
        if self.old_count <= 0:
            return None
        return (self.old_start, self.old_start + self.old_count - 1)

    @property
    def new_range(self) -> tuple[int, int] | None:
        if self.new_count <= 0:
            return None
        return (self.new_start, self.new_start + self.new_count - 1)


@dataclass
class FileDiff:
    """Parsed diff information for one changed file."""

    path: str
    old_path: str | None = None
    is_new_file: bool = False
    is_deleted_file: bool = False
    is_renamed: bool = False
    hunks: list[DiffHunk] = field(default_factory=list)


@dataclass(frozen=True)
class SymbolSpan:
    """AST symbol span with signature and decorator boundaries."""

    id: str
    file: str
    name: str
    kind: str
    start_line: int
    end_line: int
    body_start_line: int
    decorator_lines: tuple[int, ...]
    signature_dump: str


@dataclass(frozen=True)
class SymbolChange:
    """Classified change to a symbol or module."""

    symbol_id: str
    file: str
    name: str
    kind: str
    change_type: str  # body_only | signature_change | added | deleted | module_level
    changed_lines: tuple[int, ...] = ()
    detail: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class DiffAnalysis:
    """Complete git diff impact classification."""

    base: str
    head: str
    changed_files: list[str]
    changes: list[SymbolChange]
    fallback_full_suite: bool = False
    fallback_reasons: list[str] = field(default_factory=list)
    has_signature_change: bool = False
    changed_lines_by_file: dict[str, set[int]] = field(default_factory=dict)

    @property
    def fallback_reason(self) -> str | None:
        return "; ".join(self.fallback_reasons) if self.fallback_reasons else None

    def to_dict(self) -> dict:
        return {
            "base": self.base,
            "head": self.head,
            "changed_files": self.changed_files,
            "changes": [c.to_dict() for c in self.changes],
            "fallback_full_suite": self.fallback_full_suite,
            "fallback_reason": self.fallback_reason,
            "fallback_reasons": self.fallback_reasons,
            "has_signature_change": self.has_signature_change,
            "changed_lines_by_file": {
                k: sorted(v) for k, v in self.changed_lines_by_file.items()
            },
        }


def is_critical_config_file(rel_path: str) -> bool:
    """Return True if path matches test/build/workflow files requiring full-suite fallback."""
    p = Path(rel_path)
    if p.name in CRITICAL_CONFIG_FILENAMES:
        return True
    if p.name.startswith("requirements") and p.name.endswith(".txt"):
        return True
    normalized = p.as_posix().removeprefix("./")
    if normalized.startswith(".github/workflows/"):
        return True
    return False


def parse_unified_diff(diff_text: str) -> list[FileDiff]:
    """Parse output of ``git diff -U0`` into structured FileDiff and DiffHunk records."""
    file_diffs: list[FileDiff] = []
    current_file: Optional[FileDiff] = None
    current_hunk: Optional[DiffHunk] = None
    removed_buf: list[str] = []
    added_buf: list[str] = []
    pending_old_path: str | None = None
    pending_is_new = False
    pending_is_deleted = False
    pending_is_renamed = False

    def _flush_hunk() -> None:
        nonlocal current_hunk, removed_buf, added_buf
        if current_file is not None and current_hunk is not None:
            current_file.hunks.append(
                DiffHunk(
                    old_start=current_hunk.old_start,
                    old_count=current_hunk.old_count,
                    new_start=current_hunk.new_start,
                    new_count=current_hunk.new_count,
                    removed_lines=tuple(removed_buf),
                    added_lines=tuple(added_buf),
                )
            )
        current_hunk = None
        removed_buf = []
        added_buf = []

    def _strip_diff_prefix(raw: str) -> str:
        raw = raw.strip()
        if raw.startswith("a/") or raw.startswith("b/"):
            return raw[2:]
        return raw

    for line in diff_text.splitlines():
        if line.startswith("diff --git "):
            _flush_hunk()
            current_file = None
            pending_old_path = None
            pending_is_new = False
            pending_is_deleted = False
            pending_is_renamed = False
            parts = line.split(" ")
            if len(parts) >= 4:
                pending_old_path = _strip_diff_prefix(parts[2])
            continue

        if line.startswith("new file mode"):
            pending_is_new = True
            continue
        if line.startswith("deleted file mode"):
            pending_is_deleted = True
            continue
        if line.startswith("rename from "):
            pending_is_renamed = True
            pending_old_path = line[len("rename from ") :].strip()
            continue
        if line.startswith("rename to "):
            pending_is_renamed = True
            continue

        if line.startswith("--- "):
            raw_old = line[4:].strip()
            if raw_old == "/dev/null":
                pending_is_new = True
                pending_old_path = None
            else:
                pending_old_path = _strip_diff_prefix(raw_old)
            continue

        if line.startswith("+++ "):
            raw_new = line[4:].strip()
            if raw_new == "/dev/null":
                pending_is_deleted = True
                path = pending_old_path or ""
            else:
                path = _strip_diff_prefix(raw_new)
            current_file = FileDiff(
                path=path,
                old_path=pending_old_path,
                is_new_file=pending_is_new,
                is_deleted_file=pending_is_deleted,
                is_renamed=pending_is_renamed,
            )
            file_diffs.append(current_file)
            continue

        if line.startswith("@@ "):
            _flush_hunk()
            m = HUNK_HEADER_RE.match(line)
            if m and current_file is not None:
                old_start = int(m.group("old_start"))
                old_count = int(m.group("old_count")) if m.group("old_count") is not None else 1
                new_start = int(m.group("new_start"))
                new_count = int(m.group("new_count")) if m.group("new_count") is not None else 1
                current_hunk = DiffHunk(
                    old_start=old_start,
                    old_count=old_count,
                    new_start=new_start,
                    new_count=new_count,
                )
            continue

        if current_hunk is not None:
            if line.startswith("-") and not line.startswith("--- "):
                removed_buf.append(line[1:])
            elif line.startswith("+") and not line.startswith("+++ "):
                added_buf.append(line[1:])

    _flush_hunk()
    return file_diffs


def _signature_dump(node: ast.AST) -> str:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        parts = [
            "async" if isinstance(node, ast.AsyncFunctionDef) else "sync",
            node.name,
            ast.dump(node.args, include_attributes=False),
            ast.dump(node.returns, include_attributes=False) if node.returns else "None",
        ]
        return "|".join(parts)
    if isinstance(node, ast.ClassDef):
        bases = ",".join(ast.dump(b, include_attributes=False) for b in node.bases)
        kws = ",".join(ast.dump(k, include_attributes=False) for k in node.keywords)
        return f"class|{node.name}|{bases}|{kws}"
    return ""


def extract_symbol_spans(rel_path: str, source: str) -> list[SymbolSpan]:
    """Extract ordered symbol spans with signature and decorator metadata from Python source."""
    try:
        tree = ast.parse(source, filename=rel_path)
    except SyntaxError:
        return []

    test_file = is_test_file(rel_path)
    spans: list[SymbolSpan] = []

    def _walk(stmts: list[ast.stmt], class_stack: list[str]) -> None:
        for stmt in stmts:
            if isinstance(stmt, ast.ClassDef):
                qual = "::".join(class_stack + [stmt.name])
                sym_id = f"{rel_path}::{qual}"
                dec_lines: list[int] = []
                for dec in stmt.decorator_list:
                    dec_lines.extend(range(dec.lineno, (dec.end_lineno or dec.lineno) + 1))
                body_start = stmt.body[0].lineno if stmt.body else stmt.lineno
                spans.append(
                    SymbolSpan(
                        id=sym_id,
                        file=rel_path,
                        name=stmt.name,
                        kind="class",
                        start_line=stmt.lineno,
                        end_line=stmt.end_lineno or stmt.lineno,
                        body_start_line=body_start,
                        decorator_lines=tuple(dec_lines),
                        signature_dump=_signature_dump(stmt),
                    )
                )
                _walk(stmt.body, class_stack + [stmt.name])
            elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                is_fixture = any(
                    (
                        isinstance(d, ast.Name) and d.id == "fixture"
                    )
                    or (
                        isinstance(d, ast.Attribute) and d.attr == "fixture"
                    )
                    or (
                        isinstance(d, ast.Call)
                        and (
                            (isinstance(d.func, ast.Name) and d.func.id == "fixture")
                            or (isinstance(d.func, ast.Attribute) and d.func.attr == "fixture")
                        )
                    )
                    for d in stmt.decorator_list
                )
                is_test = (
                    test_file
                    and not is_fixture
                    and stmt.name.startswith("test_")
                    and (not class_stack or class_stack[-1].startswith("Test"))
                )
                kind = "test" if is_test else "function"
                qual = "::".join(class_stack + [stmt.name])
                sym_id = f"{rel_path}::{qual}"
                dec_lines = []
                for dec in stmt.decorator_list:
                    dec_lines.extend(range(dec.lineno, (dec.end_lineno or dec.lineno) + 1))
                body_start = stmt.body[0].lineno if stmt.body else stmt.lineno
                spans.append(
                    SymbolSpan(
                        id=sym_id,
                        file=rel_path,
                        name=stmt.name,
                        kind=kind,
                        start_line=stmt.lineno,
                        end_line=stmt.end_lineno or stmt.lineno,
                        body_start_line=body_start,
                        decorator_lines=tuple(dec_lines),
                        signature_dump=_signature_dump(stmt),
                    )
                )

    _walk(tree.body, [])
    return spans


def _is_non_trivial_code_lines(lines: tuple[str, ...]) -> bool:
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            return True
    return False


def _innermost_span_for_line(spans: list[SymbolSpan], line: int) -> SymbolSpan | None:
    candidates = [s for s in spans if s.start_line <= line <= s.end_line]
    if not candidates:
        return None
    # Prefer function/test over enclosing class
    candidates.sort(key=lambda s: (0 if s.kind in ("function", "test") else 1, s.end_line - s.start_line))
    return candidates[0]


def classify_file_diff(
    fdiff: FileDiff,
    base_source: str | None,
    head_source: str | None,
) -> tuple[list[SymbolChange], list[str], set[int]]:
    """Classify changes within a single FileDiff into SymbolChanges and fallback reasons."""
    changes: list[SymbolChange] = []
    fallback_reasons: list[str] = []
    changed_new_lines: set[int] = set()

    if is_critical_config_file(fdiff.path):
        fallback_reasons.append(f"Critical configuration changed: {fdiff.path}")

    if not fdiff.path.endswith(".py"):
        return changes, fallback_reasons, changed_new_lines

    base_spans = extract_symbol_spans(fdiff.old_path or fdiff.path, base_source) if base_source else []
    head_spans = extract_symbol_spans(fdiff.path, head_source) if head_source else []
    base_by_id = {s.id: s for s in base_spans}
    head_by_id = {s.id: s for s in head_spans}

    if fdiff.is_deleted_file:
        for bs in base_spans:
            changes.append(
                SymbolChange(
                    symbol_id=bs.id,
                    file=fdiff.path,
                    name=bs.name,
                    kind=bs.kind,
                    change_type="deleted",
                    changed_lines=(),
                    detail=f"File {fdiff.path} deleted",
                )
            )
        fallback_reasons.append(f"Python module deleted: {fdiff.path}")
        changes.append(
            SymbolChange(
                symbol_id=f"mod::{fdiff.path}",
                file=fdiff.path,
                name=Path(fdiff.path).stem,
                kind="module",
                change_type="deleted",
                detail=f"Module deleted: {fdiff.path}",
            )
        )
        return changes, fallback_reasons, changed_new_lines

    if fdiff.is_new_file:
        for hs in head_spans:
            lines = tuple(range(hs.start_line, hs.end_line + 1))
            changed_new_lines.update(lines)
            changes.append(
                SymbolChange(
                    symbol_id=hs.id,
                    file=fdiff.path,
                    name=hs.name,
                    kind=hs.kind,
                    change_type="added",
                    changed_lines=lines,
                    detail=f"New {hs.kind} added in {fdiff.path}",
                )
            )
        if not head_spans and head_source and _is_non_trivial_code_lines(tuple(head_source.splitlines())):
            changes.append(
                SymbolChange(
                    symbol_id=f"mod::{fdiff.path}",
                    file=fdiff.path,
                    name=Path(fdiff.path).stem,
                    kind="module",
                    change_type="added",
                    detail=f"New module {fdiff.path}",
                )
            )
        return changes, fallback_reasons, changed_new_lines

    # Track per-symbol accumulated changed lines and classifications
    symbol_lines: dict[str, set[int]] = {}
    symbol_class_map: dict[str, SymbolSpan] = {}
    symbol_change_type: dict[str, str] = {}
    module_level_lines: set[int] = set()
    deleted_symbols: dict[str, SymbolSpan] = {}

    for hunk in fdiff.hunks:
        if hunk.new_count > 0:
            new_start, new_end = hunk.new_range  # type: ignore[misc]
            hunk_new_lines = list(range(new_start, new_end + 1))
            changed_new_lines.update(hunk_new_lines)

            for ln in hunk_new_lines:
                span = _innermost_span_for_line(head_spans, ln)
                if span is not None:
                    symbol_class_map[span.id] = span
                    symbol_lines.setdefault(span.id, set()).add(ln)
                    base_span = base_by_id.get(span.id)
                    if base_span is None:
                        symbol_change_type.setdefault(span.id, "added")
                    else:
                        if base_span.signature_dump != span.signature_dump or (
                            span.body_start_line > span.start_line
                            and span.start_line <= ln < span.body_start_line
                        ):
                            symbol_change_type[span.id] = "signature_change"
                        elif symbol_change_type.get(span.id) != "signature_change":
                            symbol_change_type[span.id] = "body_only"
                else:
                    # Check if line is a decorator on an existing symbol vs a newly added symbol
                    dec_owner: SymbolSpan | None = None
                    for hs in head_spans:
                        if ln in hs.decorator_lines:
                            dec_owner = hs
                            break
                    if dec_owner is not None and dec_owner.id not in base_by_id:
                        # Decorator of a brand-new symbol counts as part of `added`
                        symbol_class_map[dec_owner.id] = dec_owner
                        symbol_lines.setdefault(dec_owner.id, set()).add(ln)
                        symbol_change_type.setdefault(dec_owner.id, "added")
                    else:
                        if _is_non_trivial_code_lines(hunk.added_lines) or _is_non_trivial_code_lines(hunk.removed_lines):
                            module_level_lines.add(ln)
        else:
            # Pure deletion hunk (new_count == 0)
            if hunk.old_count > 0:
                old_start, old_end = hunk.old_range  # type: ignore[misc]
                for ln in range(old_start, old_end + 1):
                    bspan = _innermost_span_for_line(base_spans, ln)
                    if bspan is None:
                        if _is_non_trivial_code_lines(hunk.removed_lines):
                            module_level_lines.add(hunk.new_start)
                    else:
                        if bspan.id not in head_by_id:
                            deleted_symbols[bspan.id] = bspan
                        else:
                            # Lines deleted inside an existing symbol
                            hspan = head_by_id[bspan.id]
                            symbol_class_map[hspan.id] = hspan
                            symbol_lines.setdefault(hspan.id, set()).add(max(hspan.start_line, hunk.new_start))
                            if bspan.signature_dump != hspan.signature_dump:
                                symbol_change_type[hspan.id] = "signature_change"
                            elif symbol_change_type.get(hspan.id) != "signature_change":
                                symbol_change_type[hspan.id] = "body_only"

    # Also detect any symbols present in base_spans that disappeared completely in head_spans
    for bid, bspan in base_by_id.items():
        if bid not in head_by_id:
            deleted_symbols[bid] = bspan

    # Emit SymbolChange records
    for sid, span in symbol_class_map.items():
        ctype = symbol_change_type.get(sid, "body_only")
        # If an existing symbol's decorator changed (detected in module_level_lines or decorator diff),
        # keep module_level fallback active while also recording symbol impact
        if sid in base_by_id and base_by_id[sid].signature_dump != span.signature_dump:
            ctype = "signature_change"
        changes.append(
            SymbolChange(
                symbol_id=sid,
                file=fdiff.path,
                name=span.name,
                kind=span.kind,
                change_type=ctype,
                changed_lines=tuple(sorted(symbol_lines.get(sid, set()))),
                detail=f"{ctype} in {span.name}",
            )
        )

    for did, bspan in deleted_symbols.items():
        changes.append(
            SymbolChange(
                symbol_id=did,
                file=fdiff.path,
                name=bspan.name,
                kind=bspan.kind,
                change_type="deleted",
                changed_lines=(),
                detail=f"Deleted {bspan.kind} {bspan.name}",
            )
        )

    if module_level_lines:
        sorted_ml = tuple(sorted(module_level_lines))
        reason = (
            f"Module-level change in {fdiff.path} at line(s) "
            f"{','.join(str(x) for x in sorted_ml[:5])}"
        )
        fallback_reasons.append(reason)
        changes.append(
            SymbolChange(
                symbol_id=f"mod::{fdiff.path}",
                file=fdiff.path,
                name=Path(fdiff.path).stem,
                kind="module",
                change_type="module_level",
                changed_lines=sorted_ml,
                detail=reason,
            )
        )

    return changes, fallback_reasons, changed_new_lines


def _git_show_file(repo_root: Path, rev: str, rel_path: str) -> str | None:
    if not rev or rev == "WORKING":
        fpath = repo_root / rel_path
        if fpath.is_file():
            return fpath.read_text(encoding="utf-8", errors="replace")
        return None
    proc = subprocess.run(
        ["git", "show", f"{rev}:{rel_path}"],
        cwd=repo_root,
        capture_output=True,
        text=True,
    )
    if proc.returncode == 0:
        return proc.stdout
    return None


def get_git_diff_text(repo_root: Path, base: str, head: str) -> str:
    """Run ``git diff -U0 <base>...<head>`` with safe fallback when merge-base is absent."""
    if head == "WORKING":
        cmd = ["git", "diff", "-U0", base]
        proc = subprocess.run(cmd, cwd=repo_root, capture_output=True, text=True)
        return proc.stdout if proc.returncode == 0 else ""

    proc = subprocess.run(
        ["git", "diff", "-U0", f"{base}...{head}"],
        cwd=repo_root,
        capture_output=True,
        text=True,
    )
    if proc.returncode == 0:
        return proc.stdout

    # Fallback for disjoint/initial commits or tag comparisons without three-dot merge-base
    proc2 = subprocess.run(
        ["git", "diff", "-U0", base, head],
        cwd=repo_root,
        capture_output=True,
        text=True,
    )
    if proc2.returncode == 0:
        return proc2.stdout
    raise RuntimeError(
        f"git diff failed for {base}...{head}: {(proc.stderr or proc2.stderr).strip()}"
    )


def analyze_git_diff(
    repo_root: Path | str = ".",
    base: str = "HEAD~1",
    head: str = "HEAD",
) -> DiffAnalysis:
    """Analyze git diff between base and head into classified SymbolChanges and fallback flags."""
    root = Path(repo_root).resolve()
    diff_text = get_git_diff_text(root, base, head)
    file_diffs = parse_unified_diff(diff_text)

    all_changes: list[SymbolChange] = []
    all_reasons: list[str] = []
    changed_files: list[str] = []
    changed_lines_by_file: dict[str, set[int]] = {}

    for fd in file_diffs:
        changed_files.append(fd.path)
        base_src = None
        head_src = None
        if fd.path.endswith(".py"):
            if not fd.is_new_file:
                base_src = _git_show_file(root, base, fd.old_path or fd.path)
            if not fd.is_deleted_file:
                head_src = _git_show_file(root, head, fd.path)

        fchanges, freasons, newlines = classify_file_diff(fd, base_src, head_src)
        all_changes.extend(fchanges)
        all_reasons.extend(freasons)
        if newlines:
            changed_lines_by_file[fd.path] = newlines

    has_sig = any(c.change_type == "signature_change" for c in all_changes)
    return DiffAnalysis(
        base=base,
        head=head,
        changed_files=changed_files,
        changes=all_changes,
        fallback_full_suite=bool(all_reasons),
        fallback_reasons=list(dict.fromkeys(all_reasons)),
        has_signature_change=has_sig,
        changed_lines_by_file=changed_lines_by_file,
    )
