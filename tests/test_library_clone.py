"""Offline contracts for explicit Cadence database cellview copies."""

from __future__ import annotations

import pytest

from codify_virtuoso.cadence.library_clone import CellViewCopy, _copy_view_skill


def test_copy_view_skill_binds_explicit_source_and_target_identities() -> None:
    skill = _copy_view_skill(
        "1PDKLIB",
        "target_lib",
        CellViewCopy("AMP", "schematic", "schematic"),
    )
    assert 'dbOpenCellViewByType("1PDKLIB" "AMP" "schematic" "schematic" "r")' in skill
    assert 'dbCopyCellView(sourceCv "target_lib" "AMP" "schematic" nil nil nil)' in skill
    assert 'ddGetObj("target_lib" "AMP" "schematic")' in skill
    assert "nil nil t" not in skill


def test_copy_view_skill_rejects_injected_identity() -> None:
    with pytest.raises(ValueError, match="identifier"):
        _copy_view_skill(
            "source_lib",
            "target_lib",
            CellViewCopy('AMP") dbSave(nil)', "schematic", "schematic"),
        )
def test_copy_carries_the_cell_name_when_no_target_is_named() -> None:
    copy = CellViewCopy(cell="DEV", view="layout", view_type="maskLayout")

    assert copy.destination_cell == "DEV"
    skill = _copy_view_skill("srcLib", "dstLib", copy)
    assert 'dbCopyCellView(sourceCv "dstLib" "DEV" "layout"' in skill
    assert 'dbOpenCellViewByType("srcLib" "DEV" "layout"' in skill


def test_copy_within_one_library_renames_the_cell() -> None:
    """The same layout serving a second cell is a copy inside one library."""
    copy = CellViewCopy(cell="DEV", view="layout", view_type="maskLayout", target_cell="DEV_SIM")

    skill = _copy_view_skill("designLib", "designLib", copy)

    assert 'dbOpenCellViewByType("designLib" "DEV" "layout"' in skill
    assert 'dbCopyCellView(sourceCv "designLib" "DEV_SIM" "layout"' in skill
    assert 'ddGetObj("designLib" "DEV_SIM" "layout")' in skill


def test_copy_onto_itself_is_rejected() -> None:
    copy = CellViewCopy(cell="DEV", view="layout", view_type="maskLayout")

    with pytest.raises(ValueError, match="a copy onto itself"):
        _copy_view_skill("designLib", "designLib", copy)
