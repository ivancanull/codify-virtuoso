"""Offline contract tests for explicit OA view deletion."""

from __future__ import annotations

import pytest

from codify_virtuoso.cadence.view_delete import delete_view_skill, view_exists_skill


def test_delete_view_skill_binds_one_explicit_cellview() -> None:
    skill = delete_view_skill("design", "CELL", "schematic")
    assert 'ddGetObj("design" "CELL" "schematic")' in skill
    assert "ddDeleteObj(target)" in skill
    assert "dbDelete" not in skill


def test_view_lookup_and_delete_reject_injected_identities() -> None:
    with pytest.raises(ValueError, match="identifier"):
        view_exists_skill("design", 'CELL") dbSave(nil)', "schematic")
    with pytest.raises(ValueError, match="identifier"):
        delete_view_skill("design", "CELL", "schematic;all")
