"""Offline tests for applying a design point to a saved Maestro view in place."""

from __future__ import annotations

import stat
from pathlib import Path
from types import SimpleNamespace

import pytest

from codify_virtuoso.cadence import maestro_design_point as point
from codify_virtuoso.cadence import maestro_runner
from codify_virtuoso.cadence.maestro_common import maestro_sessions_on_view
from codify_virtuoso.cadence.view_delete import delete_view

DECK = """simulator lang=spectre
parameters A_1=2.0 A_2=A_1 B_1=15.0p \\
    C_1=5.0u D_1=10.0 E_1=1.5m
I0 (a b) resistor r=A_1
"""


def test_spice_numbers_compare_by_value_and_expressions_as_text() -> None:
    assert point.spice_number("15p") == pytest.approx(15e-12)
    assert point.spice_number("2M") == pytest.approx(2e6)
    assert point.spice_number("A_1") is None
    assert point.same_value("15p", "15.0p") and point.same_value("15p", "1.5e-11")
    assert point.same_value("A_1", "A_1") and not point.same_value("A_1", "A_2")
    assert not point.same_value("15p", "15n")


def test_deck_parameters_reads_continued_statement_only() -> None:
    values = point.deck_parameters(DECK)
    assert values["E_1"] == "1.5m" and values["A_2"] == "A_1"
    assert "r" not in values


def test_deck_parameters_rejects_repeated_assignment() -> None:
    with pytest.raises(ValueError, match="twice"):
        point.deck_parameters("parameters a=1 a=2\n")


def test_compare_to_deck_reports_value_and_missing_mismatches_and_skips_temp() -> None:
    parameters = point.deck_parameters(DECK)
    assert point.compare_to_deck({"A_1": "2.0", "B_1": "15p", "TEMP": "27"}, parameters) == []
    mismatches = point.compare_to_deck({"A_1": "6.0", "Ci": "44f"}, parameters)
    assert mismatches == [{"name": "A_1", "manifest": "6.0", "deck": "2.0"}, {"name": "Ci", "manifest": "44f", "deck": None}]


class _SessionClient:
    """maeGetSessions with two sessions on the target view: one background, one optionally in a window."""

    def __init__(self, gui_session: str | None = None) -> None:
        self.gui_session = gui_session
        self.closed: list[str] = []
        self.maestro = SimpleNamespace(close_session=self.closed.append)

    def execute_skill(self, skill: str, *, timeout: int) -> SimpleNamespace:
        if skill == "maeGetSessions()":
            return SimpleNamespace(output='("fnxSession1" "fnxSession2" "fnxSession3")', errors=[])
        if skill.startswith("list(axlGetSessionLibName"):
            view = "maestro" if ("fnxSession1" in skill or "fnxSession2" in skill) else "other"
            return SimpleNamespace(output='("lib" "TB" "{}")'.format(view), errors=[])
        if skill.startswith("let((found)"):
            title = '"ADE Assembler Editing: lib TB maestro"' if self.gui_session and self.gui_session in skill else "nil"
            return SimpleNamespace(output=title, errors=[])
        if skill.startswith("if(ddGetObj"):
            return SimpleNamespace(output="t", errors=[])
        raise AssertionError(skill)


def test_sessions_on_view_lists_only_the_target_view() -> None:
    held = maestro_sessions_on_view(_SessionClient(gui_session="fnxSession2"), "lib", "TB", view="maestro")
    assert [(entry["session"], entry["gui"]) for entry in held] == [("fnxSession1", False), ("fnxSession2", True)]


def test_guard_refuses_a_window_and_never_closes_it() -> None:
    client = _SessionClient(gui_session="fnxSession2")
    with pytest.raises(RuntimeError, match="close them first"):
        point.guard_sessions(client, "lib", "TB", "maestro", close_background=True)
    assert client.closed == []


def test_guard_closes_background_sessions_only_when_asked() -> None:
    client = _SessionClient()
    with pytest.raises(RuntimeError, match="--close-background-sessions"):
        point.guard_sessions(client, "lib", "TB", "maestro", close_background=False)
    assert point.guard_sessions(client, "lib", "TB", "maestro", close_background=True) == ["fnxSession1", "fnxSession2"]
    assert client.closed == ["fnxSession1", "fnxSession2"]


def test_delete_view_refuses_a_held_view() -> None:
    with pytest.raises(RuntimeError, match="close them before deleting"):
        delete_view(_SessionClient(), "lib", "TB", "maestro")


def _manifest() -> dict:
    return {"maestro": {"library": "lib", "cell": "TB", "view": "maestro"}, "variables": {"A_1": "2.0", "B_1": "15p"},
            "tests": [{"name": "sp", "variables": {}}]}


def test_apply_verifies_the_saved_values(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    deck = tmp_path / "input.scs"
    deck.write_text(DECK)
    client = SimpleNamespace(maestro=SimpleNamespace(open_session=lambda *a, **k: "fnxSession9", close_session=lambda s: None))
    monkeypatch.setattr(point, "validate_manifest", lambda manifest: None)
    monkeypatch.setattr(point, "guard_sessions", lambda *a, **k: [])
    monkeypatch.setattr(point, "sync_saved_variables", lambda c, m: {"sp": {"A_1": "2.0", "B_1": "15p"}})
    saved = {"A_1": "2.0", "B_1": "1.5e-11"}
    monkeypatch.setattr(point, "read_saved_maestro_setup", lambda *a, **k: {"tests": [{"name": "sp", "variables": saved}]})
    result = point.apply_design_point(client, _manifest(), source_deck=deck, close_background=False)
    assert result["status"] == "l2_design_point_verified" and result["deck_check"]["variables_checked"] == 2

    saved["B_1"] = "11.5p"
    with pytest.raises(RuntimeError, match="differ from the manifest after sync"):
        point.apply_design_point(client, _manifest(), source_deck=deck, close_background=False)


def test_apply_stops_before_any_write_when_the_deck_disagrees(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    deck = tmp_path / "input.scs"
    deck.write_text(DECK.replace("A_1=2.0", "A_1=7.5"))
    monkeypatch.setattr(point, "validate_manifest", lambda manifest: None)
    monkeypatch.setattr(point, "guard_sessions", lambda *a, **k: pytest.fail("guard reached"))
    with pytest.raises(ValueError, match="differ from the source deck"):
        point.apply_design_point(SimpleNamespace(), _manifest(), source_deck=deck, close_background=False)


def test_convert_history_psf_keeps_layout_and_skips_unreadable(tmp_path: Path) -> None:
    psf = tmp_path / "psf_tool"
    psf.write_text('#!/bin/sh\ncase "$2" in *logFile) echo not psf >&2; exit 1;; esac\ncp "$2" "$4"\n')
    psf.chmod(psf.stat().st_mode | stat.S_IEXEC)
    source = tmp_path / "results" / "Interactive.3" / "1" / "sp" / "psf"
    source.mkdir(parents=True)
    (source / "sp.sp").write_text("HEADER")
    (source / "logFile").write_text("log")
    out = point.convert_history_psf(str(tmp_path / "results" / "Interactive.3" / "x"), "Interactive.3", ["sp"], tmp_path / "ascii", psf)
    assert (tmp_path / "ascii" / "sp" / "psf" / "sp.sp").read_text() == "HEADER"
    assert list(out["tests"]["sp"]["files_sha256"]) == ["sp.sp"] and "logFile" in out["tests"]["sp"]["skipped"]
    with pytest.raises(FileExistsError):
        point.convert_history_psf(str(tmp_path / "results" / "Interactive.3"), "Interactive.3", ["sp"], tmp_path / "ascii", psf)


def test_convert_history_psf_copies_only_matching_files(tmp_path: Path) -> None:
    psf = tmp_path / "psf_tool"
    psf.write_text('#!/bin/sh\ncp "$2" "$4"\n')
    psf.chmod(psf.stat().st_mode | stat.S_IEXEC)
    for p in ("1", "2"):
        source = tmp_path / "results" / "Interactive.0" / p / "hb" / "psf"
        source.mkdir(parents=True)
        for name in ("sweephb-000_hb.fd.pss_hb", "sweephb-000_hb.fi.pss_hb", "sweephb-000_hb.td.pss_hb.tran", "element.info"):
            (source / name).write_text(name)
    out = point.convert_history_psf(str(tmp_path / "results" / "Interactive.0" / "1"), "Interactive.0", ["hb"],
                                    tmp_path / "ascii", psf, only=point.READER_PSF_FILES)
    for p in ("1", "2"):
        assert sorted(x.name for x in (tmp_path / "ascii" / p / "hb" / "psf").iterdir()) == ["sweephb-000_hb.fd.pss_hb"]
        assert len(out["points"][p]["hb"]["excluded"]) == 3
    assert out["only"] == list(point.READER_PSF_FILES)


def test_runner_closes_only_a_session_it_opened(monkeypatch: pytest.MonkeyPatch) -> None:
    closed: list[str] = []
    client = SimpleNamespace(execute_skill=lambda *a, **k: SimpleNamespace(output="t", errors=[]),
                             maestro=SimpleNamespace(close_gui_session=lambda s, save: closed.append(s),
                                                     save_setup=lambda *a, **k: None,
                                                     run_and_wait=lambda **k: ('"Interactive.1"', "done")))
    monkeypatch.setattr(maestro_runner, "read_saved_setup", lambda c, s: {"tests": ["sp"]})
    monkeypatch.setattr(maestro_runner, "read_history_results", lambda c, s, h: {"results_dir": "/r/Interactive.1/x", "tests": {"sp": []}})
    monkeypatch.setattr(maestro_runner, "read_history_point_statuses", lambda d, h: {"1": {"sp": {"status": "passed"}}})
    monkeypatch.setattr(maestro_runner, "read_point_conditions", lambda d, h, p, t: {"temperature": "27", "model_sections": []})
    monkeypatch.setattr(maestro_runner, "_require_exact_test_history", lambda **k: None)
    for opened, expected in ((True, ["fnxSession4"]), (False, [])):
        closed.clear()
        monkeypatch.setattr(maestro_runner, "_resolve_gui_session", lambda *a, opened=opened: ("fnxSession4", opened))
        maestro_runner.run_saved_maestro(client, "lib", "TB", timeout=10, close_opened_session=True)
        assert closed == expected
