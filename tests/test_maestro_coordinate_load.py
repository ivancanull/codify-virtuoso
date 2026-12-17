"""Offline contract tests for loading a coordinate into a saved Maestro view."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from codify_virtuoso.cadence.maestro_coordinate_load import (
    assert_switch_view_list,
    load_coordinate,
    shadowing_variables,
)


def manifest(*, switch_view_list=None, test_variables=None) -> dict:
    document = {
        "schema_version": "0.3",
        "kind": "maestro_multi_analysis_manifest",
        "oa": {"library": "LIB", "cell": "TB", "view": "schematic"},
        "maestro": {"library": "LIB", "cell": "TB", "view": "maestro",
                    "corner": "Nominal", "simulator": "spectre"},
        "variables": {"VDD": "3.3"},
        "tests": [
            {"name": "dc_op", "analysis": {"name": "dc", "options": {"saveOppoint": True}},
             "variables": dict(test_variables or {}),
             "outputs": [{"name": "o", "output_type": "net", "signal_name": "OUT"}]},
            {"name": "sp_2port", "analysis": {"name": "sp", "options": {"start": "1G"}},
             "variables": {},
             "outputs": [{"name": "o", "output_type": "net", "signal_name": "OUT"}]},
        ],
        "provenance": {"research_question": "q"},
    }
    if switch_view_list is not None:
        document["switch_view_list"] = switch_view_list
    return document


class FakeMaestro:
    def __init__(self, owner):
        self.owner = owner

    def open_session(self, lib, cell, *a, **k):
        self.owner.opened.append(("background", lib, cell))
        return "bg1"

    def open_gui_session(self, lib, cell, *a, **k):
        self.owner.opened.append(("gui", lib, cell))
        return "gui1"

    def close_session(self, session):
        self.owner.closed.append(session)

    def set_var(self, name, value, **k):
        scope = k.get("type_value") or "GLOBAL"
        self.owner.written.setdefault(scope, {})[name] = value

    def save_setup(self, lib, cell, **k):
        self.owner.saved = True


class FakeClient:
    """Answers switchViewList reads and maeGetVar from what set_var recorded."""

    def __init__(self, stored_lists, *, drift=None):
        self.maestro = FakeMaestro(self)
        self.stored_lists = stored_lists
        self.drift = drift or {}
        self.opened: list = []
        self.closed: list = []
        self.written: dict = {}
        self.saved = False

    def execute_skill(self, skill, **_k):
        if "switchViewList" in skill:
            test = skill.split('maeGetTestSession("')[1].split('"')[0]
            views = self.stored_lists[test]
            return SimpleNamespace(output="(" + " ".join(f'"{v}"' for v in views) + ")", errors=[])
        if "maeGetVar" in skill:
            name = skill.split('maeGetVar("')[1].split('"')[0]
            # A global read is answered from the global writes only, so it can
            # never stand in for the per-test check that gates the load.
            if '?typeName "test"' not in skill:
                return SimpleNamespace(output=f'"{self.written.get("GLOBAL", {}).get(name)}"', errors=[])
            test = skill.split('?typeValue "')[1].split('"')[0]
            stored = self.written.get(f'("{test}")', {})
            return SimpleNamespace(output=f'"{self.drift.get(name, stored.get(name))}"', errors=[])
        raise AssertionError(f"unexpected skill: {skill}")


STOCK = ["spectre", "schematic"]
BOUND = ["calibre", "schematic_sim", "spectre", "schematic"]


def test_a_test_local_variable_that_would_shadow_the_coordinate_is_named() -> None:
    assert shadowing_variables(manifest(test_variables={"Re": "5"}), {"Re": "15"}) == {"dc_op": ["Re"]}
    assert shadowing_variables(manifest(test_variables={"AC_IN": "0"}), {"Re": "15"}) == {}


def test_loading_refuses_when_a_test_local_variable_would_shadow_the_coordinate() -> None:
    client = FakeClient({"dc_op": BOUND, "sp_2port": BOUND})
    with pytest.raises(ValueError, match="test-local variables would override"):
        load_coordinate(client, manifest(switch_view_list=BOUND, test_variables={"Re": "5"}), {"Re": "15"})
    assert client.written == {}


def test_loading_refuses_when_one_test_drifted_off_the_declared_view_list() -> None:
    """The defect this check exists for: a subset of tests left on the stock list."""
    client = FakeClient({"dc_op": BOUND, "sp_2port": STOCK})
    with pytest.raises(RuntimeError, match="do not carry the manifest switch view list"):
        load_coordinate(client, manifest(switch_view_list=BOUND), {"Re": "15"})
    assert client.written == {}
    assert client.saved is False


def test_a_manifest_without_a_declared_list_reports_what_it_found() -> None:
    client = FakeClient({"dc_op": STOCK, "sp_2port": STOCK})
    result = load_coordinate(client, manifest(), {"Re": "15"})
    assert result["switch_view_list"] == {"dc_op": STOCK, "sp_2port": STOCK}


def test_every_variable_is_read_back_and_a_silent_one_is_caught() -> None:
    client = FakeClient({"dc_op": BOUND, "sp_2port": BOUND}, drift={"Rb": "0"})
    with pytest.raises(RuntimeError, match="did not take at test scope"):
        load_coordinate(client, manifest(switch_view_list=BOUND), {"Re": "15", "Rb": "10"})


def test_a_good_load_saves_and_returns_every_variable() -> None:
    client = FakeClient({"dc_op": BOUND, "sp_2port": BOUND})
    result = load_coordinate(client, manifest(switch_view_list=BOUND), {"Re": "15", "Rb": "10"})
    assert result["variables_per_test"] == {
        "dc_op": {"Re": "15", "Rb": "10"},
        "sp_2port": {"Re": "15", "Rb": "10"},
    }
    assert result["saved"] is True
    assert client.saved is True


def test_a_gui_load_leaves_the_session_open_and_a_background_load_closes_it() -> None:
    gui = FakeClient({"dc_op": BOUND, "sp_2port": BOUND})
    assert load_coordinate(gui, manifest(switch_view_list=BOUND), {"Re": "15"}, open_gui=True)["opened_gui"]
    assert gui.closed == []

    background = FakeClient({"dc_op": BOUND, "sp_2port": BOUND})
    load_coordinate(background, manifest(switch_view_list=BOUND), {"Re": "15"})
    assert background.closed == ["bg1"]


def test_an_empty_coordinate_is_refused() -> None:
    client = FakeClient({"dc_op": BOUND, "sp_2port": BOUND})
    with pytest.raises(ValueError, match="at least one variable"):
        load_coordinate(client, manifest(switch_view_list=BOUND), {})


def test_assert_switch_view_list_passes_when_every_test_agrees() -> None:
    client = FakeClient({"dc_op": BOUND, "sp_2port": BOUND})
    assert assert_switch_view_list(client, manifest(switch_view_list=BOUND), session="s") == {
        "dc_op": BOUND, "sp_2port": BOUND}


def test_the_coordinate_is_written_globally_and_at_test_scope_for_every_test() -> None:
    """Every test gets the value, because a test-local value overrides the global one.

    The first version wrote only globally and verified globally, while the
    tests kept their own old values. The global write now only keeps the
    Global Variables pane current; every test is still written and checked.
    """
    client = FakeClient({"dc_op": BOUND, "sp_2port": BOUND})
    loaded = load_coordinate(client, manifest(switch_view_list=BOUND), {"VDD": "3.0"})

    assert client.written == {
        "GLOBAL": {"VDD": "3.0"},
        '("dc_op")': {"VDD": "3.0"},
        '("sp_2port")': {"VDD": "3.0"},
    }
    assert loaded["variables_global"] == {"VDD": "3.0"}


def test_a_variable_that_took_in_one_test_but_not_another_is_caught() -> None:
    client = FakeClient({"dc_op": BOUND, "sp_2port": BOUND})

    original = client.maestro.set_var

    def only_first(name, value, **k):
        if k.get("type_value") == '("sp_2port")':
            return
        original(name, value, **k)

    client.maestro.set_var = only_first

    with pytest.raises(RuntimeError, match="sp_2port.VDD"):
        load_coordinate(client, manifest(switch_view_list=BOUND), {"VDD": "3.0"})
