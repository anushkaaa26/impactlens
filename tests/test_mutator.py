"""Tests for diff-scoped AST mutator across all 5 operators and isolation guarantees."""

from __future__ import annotations

import ast
from pathlib import Path

from impactlens.mutator import (
    ALL_OPERATORS,
    OPERATOR_BINOP_SWAP,
    OPERATOR_BOOL_FLIP,
    OPERATOR_COMPARE_FLIP,
    OPERATOR_INT_OFF_BY_ONE,
    OPERATOR_RETURN_NONE,
    apply_mutant_temporarily,
    generate_mutants_for_source,
)


SAMPLE_SOURCE = """\
def evaluate(count: int, flag: bool) -> int:
    untouched = 999
    if count >= 5 and flag is False:
        pass
    if count == 10:
        val = count + 3
        return val * 2
    if flag:
        return 7
    return None
"""


def test_mutator_covers_all_five_operators_and_respects_diff_scope() -> None:
    # Only lines 3..9 are in diff scope; line 2 (untouched = 999) must NOT be mutated
    diff_lines = {3, 4, 5, 6, 7, 8, 9, 10}
    mutants = generate_mutants_for_source(
        file_path="sample.py",
        source=SAMPLE_SOURCE,
        diff_lines=diff_lines,
        max_mutants=12,
    )
    operators_seen = {m.operator for m in mutants}
    assert set(ALL_OPERATORS).issubset(operators_seen)
    assert OPERATOR_COMPARE_FLIP in operators_seen
    assert OPERATOR_BINOP_SWAP in operators_seen
    assert OPERATOR_INT_OFF_BY_ONE in operators_seen
    assert OPERATOR_BOOL_FLIP in operators_seen
    assert OPERATOR_RETURN_NONE in operators_seen

    for m in mutants:
        assert m.lineno in diff_lines
        assert m.lineno != 2
        assert "untouched = 999" in m.mutated_source
        # Every mutant must be valid parseable Python with exactly one isolated mutation
        ast.parse(m.mutated_source)


def test_mutator_respects_cap_of_eight_and_restores_file_cleanly(tmp_path: Path) -> None:
    mutants = generate_mutants_for_source(
        file_path="mod.py",
        source=SAMPLE_SOURCE,
        diff_lines=None,
        max_mutants=8,
    )
    assert len(mutants) == 8

    target = tmp_path / "mod.py"
    target.write_text(SAMPLE_SOURCE, encoding="utf-8")
    try:
        with apply_mutant_temporarily(tmp_path, mutants[0]):
            assert target.read_text(encoding="utf-8") == mutants[0].mutated_source
            raise RuntimeError("simulated test crash")
    except RuntimeError:
        pass
    # Original content must be restored even after an exception
    assert target.read_text(encoding="utf-8") == SAMPLE_SOURCE
