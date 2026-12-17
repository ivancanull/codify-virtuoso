"""Load one coordinate into a saved Maestro view for interactive inspection.

This is the interactive counterpart to `maestro_coordinate_runner`, which runs a
coordinate temporarily and deliberately leaves the saved view untouched. Here
the coordinate is written into the saved view and kept, because the point is to
hand a human a setup they can look at, re-run, and probe.

That makes the checks matter more than the writes. A setup whose switch view
list has drifted, or whose test-local variables quietly override the
coordinate, still opens and still produces numbers -- wrong ones that look
right. So every load asserts the setup means what the manifest says before it
changes anything, and refuses rather than warns.
"""

from __future__ import annotations

from typing import Any

from .maestro_common import switch_view_list_get_skill
from .maestro_multi_analysis import declared_switch_view_list, validate_manifest
from .maestro_readback import parse_skill_datum


def _require(result: Any, what: str) -> str:
    if getattr(result, "errors", None):
        raise RuntimeError("{} failed: {}".format(what, result.errors))
    return str(getattr(result, "output", "") or "")


def shadowing_variables(manifest: dict[str, Any], overrides: dict[str, str]) -> dict[str, list[str]]:
    """Coordinate variables a test would override with its own local value.

    A test-local variable wins over the global one, so a coordinate written
    globally would be silently ignored for that test.
    """
    return {
        test["name"]: sorted(set(test.get("variables", {})) & set(overrides))
        for test in manifest["tests"]
        if set(test.get("variables", {})) & set(overrides)
    }


def read_switch_view_lists(client: Any, manifest: dict[str, Any], *, session: str) -> dict[str, list[str]]:
    """Read every test's switch view list from one open session."""
    return {
        test["name"]: parse_skill_datum(
            _require(
                client.execute_skill(
                    switch_view_list_get_skill(test["name"], session=session), timeout=30
                ),
                "switchViewList readback for {}".format(test["name"]),
            ),
            context="switchViewList",
        )
        for test in manifest["tests"]
    }


def assert_switch_view_list(client: Any, manifest: dict[str, Any], *, session: str) -> dict[str, list[str]]:
    """Refuse unless every test already carries the manifest's declared list.

    The list is not set here. `apply_setup` and `sync_saved_switch_view_list`
    own it and prove their writes; this only checks, so a setup that drifted is
    caught before anyone reads a number off it.
    """
    declared = declared_switch_view_list(manifest)
    observed = read_switch_view_lists(client, manifest, session=session)

    if declared is None:
        return observed

    wrong = {name: views for name, views in observed.items() if views != declared}
    if wrong:
        raise RuntimeError(
            "these tests do not carry the manifest switch view list {}: {}. "
            "Synchronize the saved setup before loading a coordinate.".format(declared, wrong)
        )

    return observed


def load_coordinate(
    client: Any,
    manifest: dict[str, Any],
    overrides: dict[str, str],
    *,
    open_gui: bool = False,
    save: bool = True,
) -> dict[str, Any]:
    """Write one coordinate into the saved Maestro view and verify it took.

    Args:
        client: a connected Virtuoso client.
        manifest: the multi-analysis Maestro manifest owning the view.
        overrides: design variable name -> value, as deck-ready strings.
        open_gui: open a GUI window rather than a background session, so the
            setup is on screen for a human.
        save: persist the coordinate into the saved view.

    Returns:
        The session used, the switch view list per test, and every variable
        read back from Maestro at test scope, per test.
    """
    validate_manifest(manifest)

    if not overrides:
        raise ValueError("a coordinate must declare at least one variable")
    if not all(isinstance(k, str) and k and isinstance(v, str) and v for k, v in overrides.items()):
        raise ValueError("coordinate variables require non-empty string names and values")

    shadowed = shadowing_variables(manifest, overrides)
    if shadowed:
        raise ValueError(
            "test-local variables would override the coordinate: {}".format(shadowed)
        )

    maestro = manifest["maestro"]
    library, cell, view = maestro["library"], maestro["cell"], maestro["view"]

    session = (
        client.maestro.open_gui_session(library, cell, timeout=180, view=view)
        if open_gui
        else client.maestro.open_session(library, cell, view=view)
    )

    try:
        switch_view_lists = assert_switch_view_list(client, manifest, session=session)

        # Global and every test. A test-local variable overrides the global one,
        # so the test scope is what the simulation reads and is the gate below;
        # the global write keeps the Global Variables pane from showing stale
        # values next to the coordinate.
        tests = [test["name"] for test in manifest["tests"]]

        for name, value in sorted(overrides.items()):
            client.maestro.set_var(name, value, session=session)

        for test in tests:
            for name, value in sorted(overrides.items()):
                client.maestro.set_var(
                    name, value, type_name="test", type_value='("{}")'.format(test), session=session
                )

        # Read back at the same scope the simulation reads, per test, and every
        # variable rather than a sample.
        stored = {
            test: {
                name: _require(
                    client.execute_skill(
                        'maeGetVar("{}" ?typeName "test" ?typeValue "{}" ?session "{}")'.format(
                            name, test, session
                        ),
                        timeout=30,
                    ),
                    "maeGetVar({} of {})".format(name, test),
                ).strip().strip('"')
                for name in sorted(overrides)
            }
            for test in tests
        }

        wrong = {
            "{}.{}".format(test, name): {"stored": values[name], "requested": overrides[name]}
            for test, values in stored.items()
            for name in overrides
            if values[name] != overrides[name]
        }
        if wrong:
            raise RuntimeError("these variables did not take at test scope: {}".format(wrong))

        stored_global = {
            name: _require(
                client.execute_skill('maeGetVar("{}" ?session "{}")'.format(name, session), timeout=30),
                "maeGetVar({} global)".format(name),
            ).strip().strip('"')
            for name in sorted(overrides)
        }
        wrong_global = {
            name: {"stored": stored_global[name], "requested": value}
            for name, value in overrides.items()
            if stored_global[name] != value
        }
        if wrong_global:
            raise RuntimeError("these variables did not take at global scope: {}".format(wrong_global))

        if save:
            client.maestro.save_setup(library, cell, session=session, view=view)

        return {
            "library": library,
            "cell": cell,
            "session": session,
            "opened_gui": open_gui,
            "saved": save,
            "switch_view_list": switch_view_lists,
            "variables_per_test": stored,
            "variables_global": stored_global,
        }

    finally:
        # A GUI session is the deliverable, so it stays open for the person --
        # including after a failure, so they can see the setup that was refused.
        if not open_gui:
            client.maestro.close_session(session)
