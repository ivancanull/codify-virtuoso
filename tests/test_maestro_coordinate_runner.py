from __future__ import annotations

from types import SimpleNamespace

import pytest

from codify_virtuoso.cadence.maestro_coordinate_runner import run_maestro_coordinate, validate_coordinate


def test_validate_coordinate_rejects_empty_or_bad_values() -> None:
    with pytest.raises(ValueError, match="at least one"):
        validate_coordinate({})
    with pytest.raises(ValueError, match="nonempty"):
        validate_coordinate({"RE": ""})


class _Maestro:
    def __init__(self, owner: "_Client") -> None:
        self.owner = owner

    def open_gui_session(self, library: str, cell: str, *, view: str, timeout: int) -> str:
        assert (library, cell, view, timeout) == ("fixture_lib", "fixture_tb", self.owner.view, 120)
        return "fnxSession9"

    def run_and_wait(self, *, session: str, timeout: int) -> tuple[str, str]:
        assert session == "fnxSession9"
        assert timeout == 100
        return '"Interactive.8"', "done"

    def close_gui_session(self, session: str, *, save: bool, view: str, timeout: int) -> None:
        assert session == "fnxSession9"
        assert save is False
        assert view == self.owner.view
        self.owner.closed = True


class _Client:
    def __init__(self) -> None:
        self.values = {"RE": "10", "CE": "100f"}
        self.view = "maestro"
        self.closed = False
        self.maestro = _Maestro(self)

    def execute_skill(self, skill: str, *, timeout: int) -> SimpleNamespace:
        if skill == "maeGetSessions()":
            return SimpleNamespace(output="nil", errors=[])
        if skill.startswith("maeGetSetup") and "typeName" not in skill:
            return SimpleNamespace(output='("dc_op" "ac_small_signal")', errors=[])
        if skill.startswith("maeGetEnabledAnalysis"):
            return SimpleNamespace(output='("dc")' if "dc_op" in skill else '("ac")', errors=[])
        if skill.startswith("maeGetAnalysis"):
            return SimpleNamespace(output='(("anaName" "dc"))', errors=[])
        if skill.startswith("maeGetTestOutputs"):
            return SimpleNamespace(output='(("/OUT" net "/OUT"))', errors=[])
        if skill.startswith("asiGetDesignVarList"):
            return SimpleNamespace(output='(("RE" "10") ("CE" "100f"))', errors=[])
        if "typeName \"corners\"" in skill:
            return SimpleNamespace(output='("Nominal")', errors=[])
        if skill.startswith("maeGetVar"):
            name = skill.split('"')[1]
            return SimpleNamespace(output='"{}"'.format(self.values[name]), errors=[])
        if skill.startswith("maeSetVar"):
            _, name, _, value, *_ = skill.split('"')
            self.values[name] = value
            return SimpleNamespace(output="t", errors=[])
        if skill.startswith("maeOpenResults"):
            return SimpleNamespace(output="t", errors=[])
        if skill.startswith("asiGetResultsDir"):
            return SimpleNamespace(output='"/tmp/Interactive.8/psf/ac_small_signal"', errors=[])
        if skill == "maeGetResultTests()":
            return SimpleNamespace(output='("dc_op" "ac_small_signal")', errors=[])
        if skill.startswith("maeGetResultOutputs"):
            return SimpleNamespace(output="nil", errors=[])
        if skill == "maeCloseResults()":
            return SimpleNamespace(output="t", errors=[])
        raise AssertionError(skill)


def test_coordinate_is_restored_after_exact_history_run(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    import codify_virtuoso.cadence.maestro_coordinate_runner as module

    monkeypatch.setattr(
        module,
        "read_history_test_statuses",
        lambda results_dir, history: {"dc_op": {"status": "passed"}, "ac_small_signal": {"status": "passed"}},
    )
    client = _Client()
    result = run_maestro_coordinate(client, "fixture_lib", "fixture_tb", {"RE": "20", "CE": "200f"}, timeout=100)
    assert result["history"] == "Interactive.8"
    assert result["maestro"] == {"library": "fixture_lib", "cell": "fixture_tb", "view": "maestro"}
    assert result["coordinate_readback"]["RE"] == {"dc_op": "20", "ac_small_signal": "20"}
    assert result["coordinate_restoration"]["RE"]["dc_op"]["readback"] == "10"
    assert client.values == {"RE": "10", "CE": "100f"}
    assert client.closed is True


def test_coordinate_uses_named_maestro_view(monkeypatch: pytest.MonkeyPatch) -> None:
    import codify_virtuoso.cadence.maestro_coordinate_runner as module

    monkeypatch.setattr(
        module,
        "read_history_test_statuses",
        lambda results_dir, history: {"dc_op": {"status": "passed"}, "ac_small_signal": {"status": "passed"}},
    )
    client = _Client()
    client.view = "maestro_rf"

    result = run_maestro_coordinate(
        client,
        "fixture_lib",
        "fixture_tb",
        {"RE": "20"},
        view="maestro_rf",
        timeout=100,
    )

    assert result["maestro"]["view"] == "maestro_rf"
