"""Offline contract tests for setting a saved test's switch view list."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from codify_virtuoso.cadence.maestro_common import (
    set_switch_view_list,
    switch_view_list_get_skill,
    switch_view_list_set_skill,
)


class ScriptedClient:
    def __init__(self, *outputs: str) -> None:
        self.outputs = list(outputs)
        self.calls: list[str] = []

    def execute_skill(self, skill: str, **_kwargs: object) -> SimpleNamespace:
        self.calls.append(skill)
        return SimpleNamespace(output=self.outputs.pop(0), errors=[])


def test_the_write_goes_through_the_test_session_not_mae_set_env_option() -> None:
    skill = switch_view_list_set_skill("fit_CE", ["calibre", "schematic"], session="fnx1")
    assert 'maeGetTestSession("fit_CE" ?session "fnx1")' in skill
    assert "asiSetEnvOptionVal(ts 'switchViewList list(\"calibre\" \"schematic\"))" in skill
    assert "maeSetEnvOption" not in skill
    assert "asiGetEnvOptionVal(ts 'switchViewList)" in switch_view_list_get_skill("fit_CE", session="fnx1")


def test_the_stored_list_is_read_back_and_compared() -> None:
    client = ScriptedClient("t", '("calibre" "schematic")')
    assert set_switch_view_list(client, "fit_CE", ["calibre", "schematic"], session="s") == [
        "calibre", "schematic"]

    silent = ScriptedClient("t", '("schematic")')
    with pytest.raises(RuntimeError, match="switchViewList holds"):
        set_switch_view_list(silent, "fit_CE", ["calibre", "schematic"], session="s")


def test_an_empty_view_list_is_refused() -> None:
    with pytest.raises(ValueError, match="nonempty"):
        switch_view_list_set_skill("fit_CE", [], session="s")


# --- the manifest-declared list -----------------------------------------------

from codify_virtuoso.cadence.maestro_multi_analysis import (  # noqa: E402
    declared_switch_view_list,
    sync_saved_switch_view_list,
    validate_manifest,
    validate_switch_view_list,
)


def _manifest(**extra: object) -> dict:
    document = {
        "schema_version": "0.3",
        "kind": "maestro_multi_analysis_manifest",
        "oa": {"library": "LIB", "cell": "TB", "view": "schematic"},
        "maestro": {"library": "LIB", "cell": "TB", "view": "maestro",
                    "corner": "Nominal", "simulator": "spectre"},
        "variables": {"VDD": "3.3"},
        "tests": [{"name": "dc_op", "analysis": {"name": "dc", "options": {"saveOppoint": True}},
                   "variables": {},
                   "outputs": [{"name": "o", "output_type": "net", "signal_name": "OUT"}]}],
        "provenance": {"research_question": "q"},
    }
    document.update(extra)
    return document


def test_the_list_is_optional_so_manifests_written_before_it_stay_valid() -> None:
    validate_manifest(_manifest())
    assert declared_switch_view_list(_manifest()) is None
    assert declared_switch_view_list(_manifest(switch_view_list=["calibre"])) == ["calibre"]


def test_a_malformed_list_is_refused_rather_than_ignored() -> None:
    for bad in ([], "calibre", [""], ["calibre", "calibre"], [1]):
        with pytest.raises(ValueError):
            validate_switch_view_list(_manifest(switch_view_list=bad))


def test_synchronizing_binds_every_test_and_saves() -> None:
    class Maestro:
        def __init__(self, owner): self.owner = owner
        def open_session(self, *a, **k): return "s1"
        def close_session(self, s): self.owner.closed = s
        def save_setup(self, *a, **k): self.owner.saved = True

    class Client:
        def __init__(self): self.maestro = Maestro(self); self.saved = False; self.closed = None
        def execute_skill(self, skill, **_k):
            return SimpleNamespace(output='("calibre" "schematic")', errors=[])

    client = Client()
    stored = sync_saved_switch_view_list(client, _manifest(switch_view_list=["calibre", "schematic"]))
    assert stored == {"dc_op": ["calibre", "schematic"]}
    assert client.saved is True and client.closed == "s1"


def test_synchronizing_refuses_a_manifest_that_declares_no_list() -> None:
    with pytest.raises(ValueError, match="declares no switch_view_list"):
        sync_saved_switch_view_list(object(), _manifest())
