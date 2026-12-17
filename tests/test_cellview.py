"""Offline contract tests for cellview release, Check and Save, and property reads."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from codify_virtuoso.cadence.cellview import (
    check_and_save_cellview,
    check_and_save_skill,
    parse_cellview_properties,
    parse_release_output,
    read_cellview_properties,
    release_cellview,
    release_cellview_skill,
)


class ScriptedClient:
    """Answer each execute_skill call with the next scripted output."""

    def __init__(self, *outputs: str) -> None:
        self.outputs = list(outputs)
        self.calls: list[str] = []

    def execute_skill(self, skill: str, **_kwargs: object) -> SimpleNamespace:
        self.calls.append(skill)
        return SimpleNamespace(output=self.outputs.pop(0), errors=[])


def test_release_never_touches_a_cellview_with_unsaved_changes() -> None:
    for close_windows in (False, True):
        for release_write_handles in (False, True):
            skill = release_cellview_skill(
                "lib", "CELL", "calibre",
                close_windows=close_windows, release_write_handles=release_write_handles)
            assert 'error("cellview has unsaved changes")' in skill
            assert 'dbFindOpenCellViewByName("lib" "CELL" "calibre")' in skill


def test_release_refuses_windows_and_write_handles_unless_asked() -> None:
    conservative = release_cellview_skill("lib", "CELL", "symbol")
    assert 'error("cellview is displayed in a window")' in conservative
    assert 'error("cellview is open for write")' in conservative
    assert "hiCloseWindow" not in conservative

    permissive = release_cellview_skill(
        "lib", "CELL", "calibre", close_windows=True, release_write_handles=True)
    assert "hiCloseWindow(w)" in permissive
    # Windows are found from the window list; cv~>hiWindows reads nil.
    assert "setof(w hiGetWindowList() w~>cellView == cv)" in permissive
    assert "hiWindows" not in permissive
    assert "open for write" not in permissive


def test_release_is_bounded_and_reports_its_counts() -> None:
    assert "cellview is still open after releasing handles" in release_cellview_skill("l", "c", "v")
    assert parse_release_output(["3", "1"]) == (3, 1)
    client = ScriptedClient('("ok" (2 1))')
    result = release_cellview(client, "lib", "CELL", "calibre", close_windows=True)
    assert (result["handles_released"], result["windows_closed"]) == (2, 1)


def test_check_and_save_saves_an_in_memory_copy_in_place() -> None:
    skill = check_and_save_skill("lib", "CELL", "calibre")
    # The copy a generator opened is found first, so no second handle is made.
    assert skill.index("dbFindOpenCellViewByName") < skill.index("dbOpenCellViewByType")
    assert "schCheck(cv)" in skill and "dbSave(cv)" in skill
    assert "when(opened dbClose(cv))" in skill


def test_check_and_save_returns_counts_rather_than_raising() -> None:
    client = ScriptedClient('("ok" (0 2 "in_memory"))')
    result = check_and_save_cellview(client, "lib", "CELL", "calibre")
    assert (result["errors"], result["warnings"], result["handle"]) == (0, 2, "in_memory")


def test_properties_keep_strings_verbatim_and_print_everything_else() -> None:
    value = [["CALVIEW", "TRUE"], ["lastSchematicExtraction", "Sep 25 03:21:13 2026"], ["pin#", "4"]]
    assert parse_cellview_properties(value) == {
        "CALVIEW": "TRUE", "lastSchematicExtraction": "Sep 25 03:21:13 2026", "pin#": "4"}
    assert parse_cellview_properties(None) == {}
    assert read_cellview_properties(ScriptedClient('("ok" (("CALVIEW" "TRUE")))'), "l", "c", "v") == {
        "CALVIEW": "TRUE"}


def test_every_builder_rejects_injected_identities() -> None:
    for builder in (release_cellview_skill, check_and_save_skill):
        with pytest.raises(ValueError, match="identifier"):
            builder("lib", 'CELL") dbSave(nil)', "calibre")


def test_a_refusal_comes_back_with_its_own_message() -> None:
    client = ScriptedClient('("error" "(\\"error\\" 0 t nil (\\"*Error* cellview is displayed in a window\\"))")')
    with pytest.raises(RuntimeError, match="cellview is displayed in a window"):
        release_cellview(client, "lib", "CELL", "symbol")
    assert "errset(" in client.calls[0]
