"""Create, audit, and export a narrow manifest-owned multi-test Maestro setup."""

from __future__ import annotations

import json
from pathlib import Path
import re
import time
from typing import Any

from .maestro_common import (
    BUILTIN_CORNER,
    corner_setup_skill,
    maestro_view_exists,
    read_saved_corners,
    set_switch_view_list,
    skill_atom,
)


SCHEMA_VERSION = "0.3"
RAW_OUTPUT_TYPES = {"net", "terminal"}
OUTPUT_TYPES = RAW_OUTPUT_TYPES | {"point"}
_HB_FUNDAMENTAL = re.compile(r"^\([A-Za-z_][A-Za-z0-9_]*\)$")
_MAESTRO_JOB_SWEEP_FIELDS = {"designVar", "sweepStep"}


# Any OA view name: "maestro" and "schematic" are only the conventional defaults.
MAESTRO_VIEW = re.compile(r"^[A-Za-z0-9_]+$")


def load_manifest(path: Path) -> dict[str, Any]:
    manifest = json.loads(path.read_text(encoding="utf-8"))
    validate_manifest(manifest)
    return manifest


def declared_switch_view_list(manifest: dict[str, Any]) -> list[str] | None:
    """The manifest's switch view list, or None when it declares none.

    The list is part of the saved setup, like variables and analysis options,
    so it is declared data rather than something a caller passes in. It is
    optional: a manifest that omits it leaves whatever the view already has,
    which is what every manifest written before this field did.
    """
    declared = manifest.get("switch_view_list")
    return list(declared) if declared is not None else None


def validate_switch_view_list(manifest: dict[str, Any]) -> None:
    """Validate the optional switch view list."""
    declared = manifest.get("switch_view_list")
    if declared is None:
        return
    if not isinstance(declared, list) or not declared:
        raise ValueError("switch_view_list must be a non-empty list when declared")
    if not all(isinstance(view, str) and view for view in declared):
        raise ValueError("switch_view_list entries must be non-empty strings")
    if len(set(declared)) != len(declared):
        raise ValueError("switch_view_list must not repeat a view name")


_CORNER_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]*")
_TEMPERATURE = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)")


def validate_corners(manifest: dict[str, Any]) -> None:
    """Validate the optional PVT corners: name, temperature list, and model-section overrides."""
    declared = manifest.get("corners")
    if declared is None:
        return
    if not isinstance(declared, list) or not declared:
        raise ValueError("corners must be a non-empty list when declared")
    names = []
    for corner in declared:
        if not isinstance(corner, dict) or set(corner) != {"name", "temperatures", "models"}:
            raise ValueError("each corner requires exactly name, temperatures and models")
        name = corner["name"]
        if not isinstance(name, str) or not _CORNER_NAME.fullmatch(name) or name == BUILTIN_CORNER:
            raise ValueError("corner name {!r} must be an identifier other than {}".format(name, BUILTIN_CORNER))
        temperatures = corner["temperatures"]
        if not isinstance(temperatures, list) or not temperatures or not all(
            isinstance(value, str) and _TEMPERATURE.fullmatch(value) for value in temperatures
        ) or len(set(temperatures)) != len(temperatures):
            raise ValueError("corner {} temperatures must be distinct numeric strings".format(name))
        models = corner["models"]
        if not isinstance(models, list) or not models or not all(
            isinstance(model, dict) and set(model) == {"file", "section"}
            and isinstance(model["file"], str) and model["file"] and isinstance(model["section"], str)
            for model in models
        ):
            raise ValueError("corner {} models must be file/section pairs (section empty for a file without sections)".format(name))
        if len({model["file"] for model in models}) != len(models):
            raise ValueError("corner {} repeats a model file".format(name))
        names.append(name)
    if len(set(names)) != len(names):
        raise ValueError("corner names must be unique")


def validate_manifest(manifest: dict[str, Any]) -> None:
    """Validate a saved single-DC or multi-test Maestro manifest."""
    required = {"schema_version", "kind", "oa", "maestro", "variables", "tests", "provenance"}
    missing = sorted(required - set(manifest))
    if missing:
        raise ValueError("multi-analysis Maestro manifest requires {}".format(missing))
    if manifest["schema_version"] != SCHEMA_VERSION or manifest["kind"] != "maestro_multi_analysis_manifest":
        raise ValueError("unsupported multi-analysis Maestro manifest identity")
    oa, maestro = manifest["oa"], manifest["maestro"]
    if not isinstance(oa, dict) or not isinstance(maestro, dict):
        raise ValueError("oa and maestro must be objects")
    if oa.get("library") != maestro.get("library") or oa.get("cell") != maestro.get("cell"):
        raise ValueError("OA and Maestro identities must match")
    if not MAESTRO_VIEW.fullmatch(str(oa.get("view", ""))) or not MAESTRO_VIEW.fullmatch(str(maestro.get("view", ""))) or maestro.get("simulator") != "spectre":
        raise ValueError("manifest requires schematic source and Spectre Maestro target")
    variables = manifest["variables"]
    if not isinstance(variables, dict) or not variables:
        raise ValueError("manifest requires common variables")
    if not all(isinstance(name, str) and isinstance(value, str) and value for name, value in variables.items()):
        raise ValueError("variables require non-empty string names and values")
    validate_switch_view_list(manifest)
    validate_corners(manifest)
    tests = manifest["tests"]
    if not isinstance(tests, list):
        raise ValueError("tests must be a list")
    if not tests or not all(isinstance(test, dict) for test in tests):
        raise ValueError("tests must be a non-empty list of objects")
    test_names = [test.get("name") for test in tests]
    if not all(isinstance(name, str) and name for name in test_names) or len(set(test_names)) != len(test_names):
        raise ValueError("tests require unique non-empty names")
    for test in tests:
        analysis = test.get("analysis")
        analysis_name = analysis.get("name") if isinstance(analysis, dict) else None
        if not isinstance(analysis_name, str) or not analysis_name or not isinstance(analysis.get("options"), dict):
            raise ValueError("{} requires a named analysis and analysis options".format(test["name"]))
        if not isinstance(test.get("variables"), dict) or not isinstance(test.get("outputs"), list) or not test["outputs"]:
            raise ValueError("{} requires variables and outputs".format(test["name"]))
        simulator_options = test.get("simulator_options", {})
        if not isinstance(simulator_options, dict):
            raise ValueError("{} simulator_options must be an object when declared".format(test["name"]))
        for option_name, option_value in simulator_options.items():
            if not isinstance(option_name, str) or not option_name:
                raise ValueError("{} simulator option names must be non-empty strings".format(test["name"]))
            if not (
                isinstance(option_value, (str, bool))
                or option_value is None
                or (isinstance(option_value, list) and all(isinstance(value, str) or value is None for value in option_value))
            ):
                raise ValueError("{} simulator option {!r} has an unsupported value".format(test["name"], option_name))
        temperature = variables.get("TEMP")
        if "temp" in simulator_options and temperature is not None and simulator_options["temp"] != temperature:
            raise ValueError("{} simulator temp conflicts with common TEMP".format(test["name"]))
        sweep = test.get("parametric_sweep")
        if sweep is not None:
            _validate_parametric_sweep(test, variables)
        seen: set[str] = set()
        for output in test["outputs"]:
            if not isinstance(output, dict) or output.get("output_type") not in OUTPUT_TYPES:
                raise ValueError("{} outputs must be net, terminal, or point".format(test["name"]))
            for field in ("name",):
                if not isinstance(output.get(field), str) or not output[field]:
                    raise ValueError("{} output requires {}".format(test["name"], field))
            payload = "expression" if output["output_type"] == "point" else "signal_name"
            if not isinstance(output.get(payload), str) or not output[payload]:
                raise ValueError("{} {} output requires {}".format(test["name"], output["output_type"], payload))
            if output["name"] in seen:
                raise ValueError("{} output names must be unique".format(test["name"]))
            seen.add(output["name"])
        if analysis_name == "hb":
            _validate_hb_fundamentals(analysis["options"])


def _validate_parametric_sweep(test: dict[str, Any], common_variables: dict[str, str]) -> None:
    """Keep a Maestro job sweep distinct from options for one circuit analysis."""
    sweep = test["parametric_sweep"]
    if not isinstance(sweep, dict):
        raise ValueError("{} parametric_sweep must be an object".format(test["name"]))
    variable, values = sweep.get("variable"), sweep.get("values")
    if not isinstance(variable, str) or variable not in {**common_variables, **test["variables"]}:
        raise ValueError("{} parametric_sweep variable must be a declared design variable".format(test["name"]))
    if not isinstance(values, list) or len(values) < 2 or not all(isinstance(value, str) and value for value in values):
        raise ValueError("{} parametric_sweep requires at least two non-empty string values".format(test["name"]))
    analysis_options = test["analysis"]["options"]
    misplaced = set(_MAESTRO_JOB_SWEEP_FIELDS & set(analysis_options))
    if analysis_options.get("sweep") == "Variable":
        misplaced.add("sweep")
    misplaced = sorted(misplaced)
    if misplaced:
        raise ValueError("{} analysis options must not encode Maestro job sweep fields {}; use parametric_sweep".format(test["name"], misplaced))


def _validate_hb_fundamentals(options: dict[str, object]) -> None:
    """Require the simulator-level fundamental vectors for the one-tone HB test."""
    required = ("tones", "fundfreqs", "funds", "harmonics", "maxharms")
    missing = [name for name in required if name not in options]
    if missing:
        raise ValueError("hb analysis requires explicit fundamental fields {}".format(missing))
    if options["tones"] != "Frequencies":
        raise ValueError("hb analysis tones must be Frequencies")
    frequencies, harmonics = options["fundfreqs"], options["maxharms"]
    if not isinstance(frequencies, list) or not frequencies or not all(
        isinstance(value, str) and _HB_FUNDAMENTAL.fullmatch(value) for value in frequencies
    ):
        raise ValueError("hb analysis fundfreqs must be non-empty expressions such as ['(FIN)']")
    if not isinstance(harmonics, list) or len(harmonics) != len(frequencies) or not all(
        isinstance(value, str) and value.isdecimal() and int(value) > 0 for value in harmonics
    ):
        raise ValueError("hb analysis maxharms must be positive integer strings aligned with fundfreqs")
    if options["funds"] is not None or options["harmonics"] is not None:
        raise ValueError("hb analysis funds and harmonics must be nil when frequencies define the tones")


def analysis_options(options: dict[str, object]) -> str:
    return "(" + " ".join('("{}" {})'.format(key, skill_atom(value)) for key, value in sorted(options.items())) + ")"


def declared_simulator_options(manifest: dict[str, Any], test: dict[str, Any]) -> dict[str, object]:
    """Merge per-test simulator settings with the manifest's simulator temperature."""
    options = dict(test.get("simulator_options", {}))
    temperature = manifest["variables"].get("TEMP")
    if temperature is not None:
        options["temp"] = temperature
    return options


def _require_output(result: Any, context: str) -> str:
    if result.errors:
        raise RuntimeError("{}: {}".format(context, result.errors))
    return str(result.output or "").strip()


def apply_setup(client: Any, manifest: dict[str, Any]) -> dict[str, Any]:
    """Create the manifest-owned Maestro view and return explicit readback."""
    validate_manifest(manifest)
    oa, maestro = manifest["oa"], manifest["maestro"]
    if maestro_view_exists(client, maestro["library"], maestro["cell"], view=maestro.get("view", "maestro")):
        raise FileExistsError("refusing to alter existing Maestro view {}/{}/maestro".format(maestro["library"], maestro["cell"]))
    session = client.maestro.open_session(maestro["library"], maestro["cell"], view=maestro.get("view", "maestro"))
    try:
        for test in manifest["tests"]:
            name = test["name"]
            client.maestro.create_test(name, lib=oa["library"], cell=oa["cell"], view=oa["view"], simulator=maestro["simulator"], session=session)
            client.maestro.set_analysis(name, test["analysis"]["name"], options=analysis_options(test["analysis"]["options"]), session=session)
            simulator_options = declared_simulator_options(manifest, test)
            if simulator_options:
                client.maestro.set_sim_option(name, analysis_options(simulator_options), session=session)
            # Temperature belongs to the simulator configuration, never the
            # schematic design-variable table.
            variables = {
                name: value
                for name, value in {**manifest["variables"], **test["variables"]}.items()
                if name != "TEMP"
            }
            for variable, value in sorted(variables.items()):
                client.maestro.set_var(variable, value, type_name="test", type_value='("{}")'.format(name), session=session)
            _apply_parametric_sweep(client, test, session)
            for output in test["outputs"]:
                kwargs = {"output_type": output["output_type"], "session": session}
                if output["output_type"] == "point":
                    kwargs["expr"] = output["expression"]
                else:
                    kwargs["signal_name"] = output["signal_name"]
                client.maestro.add_output(output["name"], name, **kwargs)
        client.maestro.set_corner(maestro["corner"], session=session)
        _apply_corners(client, manifest, session)
        # Every test, not only the ones a later campaign happens to read: the
        # GUI runs them all, and a test left on the stock list would netlist
        # different views from its siblings in the same setup.
        views = declared_switch_view_list(manifest)
        switch_view_lists = (
            {test["name"]: set_switch_view_list(client, test["name"], views, session=session)
             for test in manifest["tests"]}
            if views is not None else {}
        )
        client.maestro.save_setup(maestro["library"], maestro["cell"], session=session, view=maestro.get("view", "maestro"))
        readback: dict[str, Any] = {"tests": {}, "switch_view_list": switch_view_lists}
        for test in manifest["tests"]:
            name = test["name"]
            outputs = _require_output(
                client.execute_skill('mapcar(lambda((o) list(o~>name o~>type o~>signal o~>expression)) maeGetTestOutputs("{}" ?session "{}"))'.format(name, session), timeout=30),
                "maeGetTestOutputs({})".format(name),
            )
            readback["tests"][name] = {
                "enabled_analyses": _require_output(client.execute_skill('maeGetEnabledAnalysis("{}" ?session "{}")'.format(name, session), timeout=30), "maeGetEnabledAnalysis({})".format(name)),
                "analysis": _require_output(client.execute_skill('maeGetAnalysis("{}" "{}" ?session "{}")'.format(name, test["analysis"]["name"], session), timeout=30), "maeGetAnalysis({})".format(name)),
                "outputs": outputs,
            }
        return readback
    finally:
        client.maestro.close_session(session)


def extend_setup(client: Any, manifest: dict[str, Any]) -> dict[str, Any]:
    """Add only manifest tests missing from an already-audited saved setup.

    This is intentionally narrow: it never rewrites existing tests, variables,
    analyses, or outputs.  Callers must compare the existing setup with the
    manifest before using it to append a new named test.
    """
    validate_manifest(manifest)
    oa, maestro = manifest["oa"], manifest["maestro"]
    if not maestro_view_exists(client, maestro["library"], maestro["cell"], view=maestro.get("view", "maestro")):
        raise FileNotFoundError("manifest-owned Maestro view does not exist")
    session = client.maestro.open_session(maestro["library"], maestro["cell"], view=maestro.get("view", "maestro"))
    try:
        existing = _require_output(client.execute_skill('maeGetSetup(?session "{}")'.format(session), timeout=30), "maeGetSetup")
        existing_names = set(re.findall(r'"((?:\\.|[^"\\])*)"', existing))
        declared_names = {test["name"] for test in manifest["tests"]}
        unexpected = sorted(existing_names - declared_names)
        if unexpected:
            raise RuntimeError("saved Maestro setup has undeclared tests {}; refusing extension".format(unexpected))
        for test in manifest["tests"]:
            if test["name"] in existing_names:
                continue
            name = test["name"]
            client.maestro.create_test(name, lib=oa["library"], cell=oa["cell"], view=oa["view"], simulator=maestro["simulator"], session=session)
            client.maestro.set_analysis(name, test["analysis"]["name"], options=analysis_options(test["analysis"]["options"]), session=session)
            simulator_options = declared_simulator_options(manifest, test)
            if simulator_options:
                client.maestro.set_sim_option(name, analysis_options(simulator_options), session=session)
            variables = {key: value for key, value in {**manifest["variables"], **test["variables"]}.items() if key != "TEMP"}
            for variable, value in sorted(variables.items()):
                client.maestro.set_var(variable, value, type_name="test", type_value='("{}")'.format(name), session=session)
            _apply_parametric_sweep(client, test, session)
            for output in test["outputs"]:
                kwargs = {"output_type": output["output_type"], "session": session}
                if output["output_type"] == "point":
                    kwargs["expr"] = output["expression"]
                else:
                    kwargs["signal_name"] = output["signal_name"]
                client.maestro.add_output(output["name"], name, **kwargs)
        client.maestro.set_corner(maestro["corner"], session=session)
        # Every test, not only the ones a later campaign happens to read: the
        # GUI runs them all, and a test left on the stock list would netlist
        # different views from its siblings in the same setup.
        views = declared_switch_view_list(manifest)
        switch_view_lists = (
            {test["name"]: set_switch_view_list(client, test["name"], views, session=session)
             for test in manifest["tests"]}
            if views is not None else {}
        )
        client.maestro.save_setup(maestro["library"], maestro["cell"], session=session, view=maestro.get("view", "maestro"))
        readback: dict[str, Any] = {"tests": {}, "switch_view_list": switch_view_lists}
        for test in manifest["tests"]:
            name = test["name"]
            readback["tests"][name] = {
                "enabled_analyses": _require_output(client.execute_skill('maeGetEnabledAnalysis("{}" ?session "{}")'.format(name, session), timeout=30), "maeGetEnabledAnalysis({})".format(name)),
                "analysis": _require_output(client.execute_skill('maeGetAnalysis("{}" "{}" ?session "{}")'.format(name, test["analysis"]["name"], session), timeout=30), "maeGetAnalysis({})".format(name)),
                "outputs": _require_output(client.execute_skill('mapcar(lambda((o) list(o~>name o~>type o~>signal o~>expression)) maeGetTestOutputs("{}" ?session "{}"))'.format(name, session), timeout=30), "maeGetTestOutputs({})".format(name)),
            }
        return {"mode": "extended_existing_setup", "readback": readback}
    finally:
        client.maestro.close_session(session)


def _apply_parametric_sweep(client: Any, test: dict[str, Any], session: str) -> None:
    sweep = test.get("parametric_sweep")
    if sweep is None:
        return
    client.maestro.set_var(
        sweep["variable"],
        ",".join(sweep["values"]),
        type_name="test",
        type_value='("{}")'.format(test["name"]),
        session=session,
    )


def sync_saved_parametric_sweeps(client: Any, manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Apply only manifest-declared parametric sweeps to an existing setup."""
    validate_manifest(manifest)
    maestro = manifest["maestro"]
    session = client.maestro.open_session(maestro["library"], maestro["cell"], view=maestro.get("view", "maestro"))
    try:
        applied: dict[str, dict[str, Any]] = {}
        for test in manifest["tests"]:
            sweep = test.get("parametric_sweep")
            if sweep is None:
                continue
            _apply_parametric_sweep(client, test, session)
            applied[test["name"]] = {"variable": sweep["variable"], "values": sweep["values"]}
        if not applied:
            raise ValueError("manifest declares no parametric sweeps to synchronize")
        client.maestro.save_setup(maestro["library"], maestro["cell"], session=session, view=maestro.get("view", "maestro"))
        return applied
    finally:
        client.maestro.close_session(session)


def sync_saved_variables(client: Any, manifest: dict[str, Any]) -> dict[str, dict[str, str]]:
    """Apply manifest variables at the declared test scope used by setup creation."""
    validate_manifest(manifest)
    variables = {name: value for name, value in manifest["variables"].items() if name != "TEMP"}
    if not variables:
        raise ValueError("manifest declares no non-temperature variables to synchronize")
    maestro = manifest["maestro"]
    session = client.maestro.open_session(maestro["library"], maestro["cell"], view=maestro.get("view", "maestro"))
    try:
        applied: dict[str, dict[str, str]] = {}
        for test in manifest["tests"]:
            test_variables = {**variables, **test["variables"]}
            for name, value in sorted(test_variables.items()):
                client.maestro.set_var(
                    name,
                    value,
                    type_name="test",
                    type_value='("{}")'.format(test["name"]),
                    session=session,
                )
            applied[test["name"]] = test_variables
        client.maestro.save_setup(maestro["library"], maestro["cell"], session=session, view=maestro.get("view", "maestro"))
        return applied
    finally:
        client.maestro.close_session(session)


def _apply_corners(client: Any, manifest: dict[str, Any], session: str) -> None:
    for corner in manifest.get("corners", []):
        _require_output(client.execute_skill(corner_setup_skill(corner, session=session), timeout=60),
                        "corner {}".format(corner["name"]))


def corner_differences(declared: list[dict[str, Any]], saved: dict[str, dict[str, Any]]) -> list[str]:
    """Where the saved corners differ from the declared ones (the built-in Nominal corner aside)."""
    differences = []
    extra = sorted(set(saved) - {corner["name"] for corner in declared} - {BUILTIN_CORNER})
    if extra:
        differences.append("saved corners not declared: {}".format(extra))
    for corner in declared:
        stored = saved.get(corner["name"])
        if stored is None:
            differences.append("corner {} is missing".format(corner["name"]))
            continue
        if not stored.get("enabled"):
            differences.append("corner {} is disabled".format(corner["name"]))
        if stored.get("temperatures") != corner["temperatures"]:
            differences.append("corner {} temperatures {} != {}".format(corner["name"], stored.get("temperatures"), corner["temperatures"]))
        # Order matters: the models are included in this order in every corner point's netlist.
        if [(m["file"], m["section"]) for m in stored.get("models", [])] != [(m["file"], m["section"]) for m in corner["models"]]:
            differences.append("corner {} models {} != {}".format(corner["name"], stored.get("models"), corner["models"]))
    return differences


def sync_saved_corners(client: Any, manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Create or update the declared PVT corners of an existing saved view in place, and verify them.

    A saved corner the manifest does not declare (other than the built-in Nominal) stops the sync:
    removing a corner is not done implicitly.
    """
    validate_manifest(manifest)
    declared = manifest.get("corners")
    if not declared:
        raise ValueError("manifest declares no corners to synchronize")
    maestro = manifest["maestro"]
    view = maestro.get("view", "maestro")
    session = client.maestro.open_session(maestro["library"], maestro["cell"], view=view)
    try:
        extra = sorted(set(read_saved_corners(client, session)) - {corner["name"] for corner in declared} - {BUILTIN_CORNER})
        if extra:
            raise ValueError("saved corners not declared by the manifest: {}".format(extra))
        _apply_corners(client, manifest, session)
        client.maestro.save_setup(maestro["library"], maestro["cell"], session=session, view=view)
    finally:
        client.maestro.close_session(session)

    session = client.maestro.open_session(maestro["library"], maestro["cell"], "r", view=view)
    try:
        saved = read_saved_corners(client, session)
    finally:
        client.maestro.close_session(session)
    differences = corner_differences(declared, saved)
    if differences:
        raise RuntimeError("saved corners differ from the manifest after sync: {}".format(differences))
    return saved


def sync_saved_switch_view_list(client: Any, manifest: dict[str, Any]) -> dict[str, list[str]]:
    """Apply the manifest's switch view list to every test of an existing view.

    `apply_setup` refuses a view that already exists, so this is how a saved
    setup takes a changed declaration. Each write is read back and compared by
    `set_switch_view_list`, because the setter's return value does not prove the
    option took.
    """
    validate_manifest(manifest)
    views = declared_switch_view_list(manifest)
    if views is None:
        raise ValueError("manifest declares no switch_view_list to synchronize")
    maestro = manifest["maestro"]
    session = client.maestro.open_session(maestro["library"], maestro["cell"], view=maestro.get("view", "maestro"))
    try:
        stored = {
            test["name"]: set_switch_view_list(client, test["name"], views, session=session)
            for test in manifest["tests"]
        }
        client.maestro.save_setup(maestro["library"], maestro["cell"], session=session, view=maestro.get("view", "maestro"))
        return stored
    finally:
        client.maestro.close_session(session)


def sync_saved_analysis_options(
    client: Any, manifest: dict[str, Any], test_names: list[str]
) -> dict[str, dict[str, Any]]:
    """Apply analysis options for explicitly named existing tests only."""
    validate_manifest(manifest)
    if not test_names or len(set(test_names)) != len(test_names):
        raise ValueError("provide each saved Maestro test exactly once")
    maestro = manifest["maestro"]
    tests = [selected_test(manifest, name) for name in test_names]
    session = client.maestro.open_session(maestro["library"], maestro["cell"], view=maestro.get("view", "maestro"))
    try:
        applied: dict[str, dict[str, Any]] = {}
        for test in tests:
            client.maestro.set_analysis(
                test["name"],
                test["analysis"]["name"],
                options=analysis_options(test["analysis"]["options"]),
                session=session,
            )
            applied[test["name"]] = {
                "analysis": test["analysis"]["name"],
                "options": test["analysis"]["options"],
            }
        client.maestro.save_setup(maestro["library"], maestro["cell"], session=session, view=maestro.get("view", "maestro"))
        return applied
    finally:
        client.maestro.close_session(session)


def selected_test(manifest: dict[str, Any], name: str) -> dict[str, Any]:
    """Return one declared test; do not infer it from GUI focus or history."""
    validate_manifest(manifest)
    for test in manifest["tests"]:
        if test["name"] == name:
            return test
    raise ValueError("test {!r} is not declared by the manifest".format(name))


def _wait_for_nonempty_deck(deck: Path, *, timeout: float = 120.0) -> None:
    """Wait for Maestro's asynchronous point netlisting to materialize its deck."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if deck.is_file() and deck.stat().st_size > 0:
            return
        time.sleep(0.25)
    if deck.is_file() and deck.stat().st_size > 0:
        return
    raise RuntimeError("Maestro export produced no non-empty netlist/input.scs")


def export_test_netlist(
    client: Any,
    manifest: dict[str, Any],
    test_name: str,
    output_dir: Path,
) -> dict[str, Any]:
    """Export one saved test/corner deck without changing Maestro setup or running it."""
    test = selected_test(manifest, test_name)
    maestro = manifest["maestro"]
    # L3 netlist export uses an explicit background session.  Opening a GUI
    # session for a multi-test setup can prompt for an ambiguous selected test.
    session = client.maestro.open_session(maestro["library"], maestro["cell"], view=maestro.get("view", "maestro"))
    try:
        client.maestro.create_netlist_for_corner(
            test["name"], maestro["corner"], str(output_dir), session=session
        )
        _wait_for_nonempty_deck(output_dir / "netlist" / "input.scs")
    finally:
        client.maestro.close_session(session)
    deck = output_dir / "netlist" / "input.scs"
    return {"deck": str(deck), "deck_check": validate_test_deck(deck, manifest, test_name)}


def validate_test_deck(deck: Path, manifest: dict[str, Any], test_name: str) -> dict[str, Any]:
    """Check a creation-manifest-owned deck against its declared facts."""
    test = selected_test(manifest, test_name)
    oa = manifest["oa"]
    variables = {
        name: value
        for name, value in {**manifest["variables"], **test["variables"]}.items()
        if name != "TEMP"
    }
    return _validate_test_deck_contract(
        deck,
        design_cell=oa["cell"],
        common_variables=manifest["variables"],
        variables=variables,
        test=test,
    )


def validate_readback_export_contract(contract: dict[str, Any]) -> None:
    """Validate the supported subset derived directly from a saved-view readback."""
    if contract.get("kind") != "maestro_saved_setup_export_contract":
        raise ValueError("unsupported saved-Maestro export contract")
    oa, maestro, variables, tests = contract.get("oa"), contract.get("maestro"), contract.get("variables"), contract.get("tests")
    if not isinstance(oa, dict) or not isinstance(maestro, dict) or not isinstance(variables, dict) or not isinstance(tests, list):
        raise ValueError("saved-Maestro export contract has invalid top-level fields")
    if not all(isinstance(oa.get(key), str) and oa[key] for key in ("library", "cell")):
        raise ValueError("saved-Maestro export contract requires one source library and cell")
    if not all(isinstance(maestro.get(key), str) and maestro[key] for key in ("library", "cell", "corner", "simulator")):
        raise ValueError("saved-Maestro export contract requires explicit Maestro identity, corner, and simulator")
    if not all(isinstance(name, str) and isinstance(value, str) for name, value in variables.items()):
        raise ValueError("saved-Maestro export contract variables must be string pairs")
    names = [test.get("name") for test in tests if isinstance(test, dict)]
    if len(names) != len(tests) or not names or len(set(names)) != len(names) or not all(isinstance(name, str) and name for name in names):
        raise ValueError("saved-Maestro export contract requires unique named tests")
    for test in tests:
        analysis = test.get("analysis")
        if not isinstance(analysis, dict) or not isinstance(analysis.get("name"), str) or not isinstance(analysis.get("options"), dict):
            raise ValueError("saved-Maestro export test requires one named analysis and options")
        if not isinstance(test.get("variables"), dict) or not isinstance(test.get("outputs"), list):
            raise ValueError("saved-Maestro export test requires variables and outputs")


def selected_readback_export_test(contract: dict[str, Any], name: str) -> dict[str, Any]:
    validate_readback_export_contract(contract)
    for test in contract["tests"]:
        if test["name"] == name:
            return test
    raise ValueError("test {!r} is not declared by saved-Maestro readback".format(name))


def export_readback_test_netlist(
    client: Any,
    contract: dict[str, Any],
    test_name: str,
    output_dir: Path,
) -> dict[str, Any]:
    """Export one actual saved test using only its readback-derived contract."""
    test = selected_readback_export_test(contract, test_name)
    maestro = contract["maestro"]
    # Use a named background session so the explicit test argument is the only
    # test selector during batch export.
    session = client.maestro.open_session(maestro["library"], maestro["cell"], view=maestro.get("view", "maestro"))
    try:
        client.maestro.create_netlist_for_corner(test["name"], maestro["corner"], str(output_dir), session=session)
        _wait_for_nonempty_deck(output_dir / "netlist" / "input.scs")
    finally:
        client.maestro.close_session(session)
    deck = output_dir / "netlist" / "input.scs"
    variables = {name: value for name, value in {**contract["variables"], **test["variables"]}.items() if name != "TEMP"}
    return {
        "deck": str(deck),
        "deck_check": _validate_test_deck_contract(
            deck,
            design_cell=contract["oa"]["cell"],
            common_variables=contract["variables"],
            variables=variables,
            test=test,
        ),
    }


def _validate_test_deck_contract(
    deck: Path,
    *,
    design_cell: str,
    common_variables: dict[str, str],
    variables: dict[str, str],
    test: dict[str, Any],
) -> dict[str, Any]:
    """Check one exported deck against an explicit contract, never GUI state."""
    text = deck.read_text(encoding="utf-8", errors="replace")
    required: dict[str, re.Pattern[str]] = {
        # Virtuoso wraps long design names onto a second comment line.
        "design_cell": re.compile(
            r"^\s*//\s*Design cell name:\s*(?://\s*)?{}\b".format(re.escape(design_cell)),
            re.MULTILINE,
        ),
        "analysis_{}".format(test["analysis"]["name"]): re.compile(
            r"^\s*\S+\s+{}\b".format(re.escape(test["analysis"]["name"])), re.MULTILINE
        ),
        "design_implementation": re.compile(
            # A saved Maestro setup may netlist either a hierarchical XDUT or
            # a top-level fixture expanded directly into primitive instances.
            r"(?:^\s*XDUT\s+\([^)]*\)\s+\S+|^\s*\S+\s+\([^)]*\)\s+\S+)",
            re.MULTILINE,
        ),
    }
    for variable in variables:
        required["variable_{}".format(variable)] = re.compile(r"\b{}\s*=".format(re.escape(variable)))
    if "TEMP" in common_variables:
        required["simulator_temperature"] = re.compile(
            r"\btemp\s*=\s*{}\b".format(re.escape(common_variables["TEMP"]))
        )
    for output in test["outputs"]:
        if output["output_type"] == "point":
            continue
        signal = output["signal_name"]
        if output["output_type"] == "net":
            required["net_{}".format(signal.lstrip("/"))] = re.compile(
                r"\b{}\b".format(re.escape(signal.lstrip("/")))
            )
        else:
            instance = signal.split("/")[1]
            required["terminal_{}".format(instance)] = re.compile(
                r"^\s*{}\s+\(".format(re.escape(instance)), re.MULTILINE
            )
    if test["analysis"]["name"] == "hb":
        hb_options = test["analysis"]["options"]
        fundfreqs = " ".join(hb_options["fundfreqs"])
        maxharms = " ".join(hb_options["maxharms"])
        # Spectre may wrap HB options across '+' continuation lines.
        hb_statement = r"^\s*\S+\s+hb\b(?:[^\n]|\n(?=\+))*?"
        required["hb_fundfreqs"] = re.compile(
            hb_statement + r"\bfundfreqs\s*=\s*\[\s*{}\s*\]".format(re.escape(fundfreqs)),
            re.MULTILINE,
        )
        required["hb_maxharms"] = re.compile(
            hb_statement + r"\bmaxharms\s*=\s*\[\s*{}\s*\]".format(re.escape(maxharms)),
            re.MULTILINE,
        )
    missing = sorted(name for name, pattern in required.items() if not pattern.search(text))
    if missing:
        raise RuntimeError("exported Maestro deck disagrees with manifest: missing {}".format(missing))
    return {
        "test": test["name"],
        "analysis": test["analysis"]["name"],
        "variables": sorted(variables),
        "raw_outputs": [output["signal_name"] for output in test["outputs"] if output["output_type"] in RAW_OUTPUT_TYPES],
        "required_facts": sorted(required),
    }
