"""Read an explicit saved Maestro view into an immutable semantic artifact."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

from .maestro_common import BUILTIN_CORNER, read_saved_corners


READBACK_SCHEMA_VERSION = "0.1"
READBACK_KIND = "maestro_saved_setup_readback_manifest"


class MaestroReadbackError(RuntimeError):
    """The saved Maestro setup cannot be read as a semantic contract."""


class MaestroReadbackDriftError(MaestroReadbackError):
    """The current saved setup differs from the supplied readback artifact."""


def _escape_skill(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _require_output(result: Any, context: str) -> str:
    errors = getattr(result, "errors", None)
    if errors:
        raise MaestroReadbackError("{}: {}".format(context, errors))
    return str(getattr(result, "output", "") or "").strip()


class _SkillDatumParser:
    """Parse the small, data-only SKILL subset emitted by our read queries."""

    def __init__(self, raw: str) -> None:
        self.raw = raw
        self.index = 0

    def parse(self) -> Any:
        value = self._value()
        self._space()
        if self.index != len(self.raw):
            raise MaestroReadbackError("unexpected trailing SKILL data: {!r}".format(self.raw[self.index :]))
        return value

    def _space(self) -> None:
        while self.index < len(self.raw) and self.raw[self.index].isspace():
            self.index += 1

    def _value(self) -> Any:
        self._space()
        if self.index >= len(self.raw):
            raise MaestroReadbackError("unexpected end of SKILL data")
        marker = self.raw[self.index]
        if marker == "(":
            return self._list()
        if marker == '"':
            return self._string()
        return self._atom()

    def _list(self) -> list[Any]:
        self.index += 1
        values: list[Any] = []
        while True:
            self._space()
            if self.index >= len(self.raw):
                raise MaestroReadbackError("unterminated SKILL list")
            if self.raw[self.index] == ")":
                self.index += 1
                return values
            values.append(self._value())

    def _string(self) -> str:
        self.index += 1
        characters: list[str] = []
        while self.index < len(self.raw):
            character = self.raw[self.index]
            self.index += 1
            if character == '"':
                return "".join(characters)
            if character == "\\":
                if self.index >= len(self.raw):
                    raise MaestroReadbackError("unterminated SKILL string escape")
                escaped = self.raw[self.index]
                self.index += 1
                characters.append({"n": "\n", "r": "\r", "t": "\t"}.get(escaped, escaped))
            else:
                characters.append(character)
        raise MaestroReadbackError("unterminated SKILL string")

    def _atom(self) -> Any:
        start = self.index
        while self.index < len(self.raw) and not self.raw[self.index].isspace() and self.raw[self.index] not in "()":
            self.index += 1
        atom = self.raw[start : self.index]
        if not atom:
            raise MaestroReadbackError("invalid empty SKILL atom")
        if atom == "nil":
            return None
        if atom == "t":
            return True
        return atom


def parse_skill_datum(raw: str, *, context: str) -> Any:
    """Parse a data-only SKILL response without evaluating its contents."""
    try:
        return _SkillDatumParser(raw).parse()
    except MaestroReadbackError as error:
        raise MaestroReadbackError("{}: {}".format(context, error)) from error


def _string_list(raw: str, context: str) -> list[str]:
    value = parse_skill_datum(raw, context=context)
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise MaestroReadbackError("{} must be a list of strings: {!r}".format(context, value))
    return value


def _string_value(raw: str, context: str) -> str:
    value = parse_skill_datum(raw, context=context)
    if not isinstance(value, str) or not value:
        raise MaestroReadbackError("{} must be a non-empty string: {!r}".format(context, value))
    return value


def _optional_string_value(raw: str, context: str) -> str | None:
    """Read a string-valued option while retaining an explicit SKILL nil."""
    value = parse_skill_datum(raw, context=context)
    if value is None:
        return None
    if not isinstance(value, str) or not value:
        raise MaestroReadbackError("{} must be a non-empty string or nil: {!r}".format(context, value))
    return value


def _alist(raw: str, context: str) -> dict[str, Any]:
    value = parse_skill_datum(raw, context=context)
    if value is None:
        return {}
    if not isinstance(value, list):
        raise MaestroReadbackError("{} must be a SKILL alist: {!r}".format(context, value))
    result: dict[str, Any] = {}
    for item in value:
        if not isinstance(item, list) or len(item) != 2 or not isinstance(item[0], str):
            raise MaestroReadbackError("{} contains an invalid key/value pair: {!r}".format(context, item))
        if item[0] in result:
            raise MaestroReadbackError("{} contains duplicate key {!r}".format(context, item[0]))
        result[item[0]] = item[1]
    return result


def _string_alist(raw: str, context: str) -> dict[str, str]:
    values = _alist(raw, context)
    if not all(isinstance(value, str) for value in values.values()):
        raise MaestroReadbackError("{} must contain only string values: {!r}".format(context, values))
    return {key: str(value) for key, value in values.items()}


def _read(client: Any, expression: str, context: str) -> str:
    return _require_output(client.execute_skill(expression, timeout=30), context)


def _read_test_variables(client: Any, session: str, test: str) -> dict[str, str]:
    escaped_session, escaped_test = _escape_skill(session), _escape_skill(test)
    raw = _read(
        client,
        'let((testSession) testSession=maeGetTestSession("{}" ?session "{}") '
        'unless(testSession error("cannot read test session")) '
        'asiGetDesignVarList(testSession))'.format(escaped_test, escaped_session),
        "asiGetDesignVarList({})".format(test),
    )
    return _string_alist(raw, "test variables for {}".format(test))


def _read_outputs(client: Any, session: str, test: str) -> list[dict[str, Any]]:
    escaped_session, escaped_test = _escape_skill(session), _escape_skill(test)
    raw = _read(
        client,
        'mapcar(lambda((o) list(o~>name o~>type o~>signal '
        'if(o~>expression sprintf(nil "%L" o~>expression) nil))) '
        'maeGetTestOutputs("{}" ?session "{}"))'.format(escaped_test, escaped_session),
        "maeGetTestOutputs({})".format(test),
    )
    value = parse_skill_datum(raw, context="outputs for {}".format(test))
    if value is None:
        return []
    if not isinstance(value, list):
        raise MaestroReadbackError("outputs for {} must be a list".format(test))
    outputs: list[dict[str, Any]] = []
    for item in value:
        if not isinstance(item, list) or len(item) != 4:
            raise MaestroReadbackError("output for {} has an unexpected shape: {!r}".format(test, item))
        name, output_type, signal_name, expression = item
        if name is not None and not isinstance(name, str):
            raise MaestroReadbackError("output for {} has a malformed saved name/type: {!r}".format(test, item))
        # ICADVM stores calculator outputs with a nil type.  The nonempty
        # serialized expression is the authoritative indication of a point output.
        if output_type is None and isinstance(expression, str) and expression:
            output_type = "point"
        if not isinstance(output_type, str) or not output_type:
            raise MaestroReadbackError("output for {} lacks a string name/type: {!r}".format(test, item))
        output: dict[str, Any] = {"output_type": output_type}
        if name is not None:
            output["name"] = name
        else:
            # ADE-L migration can preserve terminal saves without assigning output names.
            output["saved_name"] = None
        if isinstance(signal_name, str) and signal_name:
            output["signal_name"] = signal_name
        if isinstance(expression, str) and expression:
            output["expression"] = expression
        outputs.append(output)
    return outputs


def _read_source_design(
    client: Any, library: str, cell: str, session: str, test: str
) -> tuple[dict[str, str], dict[str, Any] | None]:
    """Use the explicit named campaign target for the source design.

    ICADVM20.1 emits ``ASSEMBLER-8067`` when ``maeGetEnvOption`` is queried
    for ``lib`` or ``cell``; those are not valid per-test options in this
    release. The runner already has the explicit library/cell identity from
    the campaign manifest, so querying unsupported options adds warnings
    without adding evidence.
    """
    if not isinstance(library, str) or not library or not isinstance(cell, str) or not cell:
        raise MaestroReadbackError("explicit Maestro target identity must include a non-empty library and cell")
    design = {"library": library, "cell": cell}
    provenance = {
        "kind": "explicit_named_maestro_target_fallback",
        "reason": "ICADVM20.1 does not expose per-test lib/cell environment options",
        "target": design,
    }
    return design, provenance


def read_saved_maestro_setup(
    client: Any, library: str, cell: str, *, session: str, view: str = "maestro"
) -> dict[str, Any]:
    """Read one named saved Maestro setup through documented session APIs."""
    escaped_session = _escape_skill(session)
    tests = _string_list(
        _read(client, 'maeGetSetup(?session "{}")'.format(escaped_session), "maeGetSetup"),
        "maeGetSetup",
    )
    if not tests:
        raise MaestroReadbackError("saved Maestro setup contains no tests")
    if len(set(tests)) != len(tests):
        raise MaestroReadbackError("saved Maestro setup contains duplicate test names")
    corners = _string_list(
        _read(
            client,
            'maeGetSetup(?session "{}" ?typeName "corners")'.format(escaped_session),
            "maeGetSetup(corners)",
        ),
        "maeGetSetup(corners)",
    )
    records: list[dict[str, Any]] = []
    for test in tests:
        escaped_test = _escape_skill(test)
        enabled = _string_list(
            _read(
                client,
                'maeGetEnabledAnalysis("{}" ?session "{}")'.format(escaped_test, escaped_session),
                "maeGetEnabledAnalysis({})".format(test),
            ),
            "enabled analyses for {}".format(test),
        )
        if not enabled:
            raise MaestroReadbackError("Maestro test {!r} has no enabled analyses".format(test))
        analyses: list[dict[str, Any]] = []
        for analysis in enabled:
            raw = _read(
                client,
                'maeGetAnalysis("{}" "{}" ?session "{}")'.format(
                    escaped_test, _escape_skill(analysis), escaped_session
                ),
                "maeGetAnalysis({},{})".format(test, analysis),
            )
            options = _alist(raw, "analysis options for {}/{}".format(test, analysis))
            reported_name = options.pop("anaName", analysis)
            if reported_name != analysis:
                raise MaestroReadbackError(
                    "maeGetAnalysis({},{}) reported anaName {!r}".format(test, analysis, reported_name)
                )
            analyses.append({"name": analysis, "options": options})
        design, source_design_provenance = _read_source_design(client, library, cell, session, test)
        simulator = _string_value(
            _read(
                client,
                'maeGetEnvOption("{}" ?option "simExecName" ?session "{}")'.format(
                    escaped_test, escaped_session
                ),
                "maeGetEnvOption({},simExecName)".format(test),
            ),
            "simulator for {}".format(test),
        )
        simulator_options = _alist(
            _read(
                client,
                'maeGetSimOption("{}" ?session "{}")'.format(escaped_test, escaped_session),
                "maeGetSimOption({})".format(test),
            ),
            "simulator options for {}".format(test),
        )
        record: dict[str, Any] = {
            "name": test,
            "source_design": design,
            "simulator": simulator,
            "enabled_analyses": analyses,
            "variables": _read_test_variables(client, session, test),
            "simulator_options": simulator_options,
            "outputs": _read_outputs(client, session, test),
        }
        if source_design_provenance is not None:
            record["source_design_provenance"] = source_design_provenance
        records.append(record)
    setup: dict[str, Any] = {"maestro": {"library": library, "cell": cell, "view": view}, "corners": corners, "tests": records}
    # Only a view with PVT corners carries their details, so the fingerprint of a Nominal-only
    # setup is unchanged from earlier readbacks.
    if any(name != BUILTIN_CORNER for name in corners):
        setup["corner_details"] = read_saved_corners(client, session)
    return setup


def canonical_json_sha256(value: object) -> str:
    """Fingerprint semantic data independently of JSON whitespace and key order."""
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    return hashlib.sha256(encoded).hexdigest()


def setup_sha256(setup: Mapping[str, Any]) -> str:
    return canonical_json_sha256(setup)


def _common_variables(tests: list[dict[str, Any]]) -> dict[str, str]:
    variable_sets = [test["variables"] for test in tests]
    if not variable_sets:
        return {}
    common_names = set(variable_sets[0])
    for values in variable_sets[1:]:
        common_names &= set(values)
    return {
        name: variable_sets[0][name]
        for name in sorted(common_names)
        if all(values[name] == variable_sets[0][name] for values in variable_sets[1:])
    }


def _execution_contract(setup: Mapping[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
    """Derive the currently supported export contract without inventing facts."""
    reasons: list[str] = []
    tests = setup.get("tests")
    maestro = setup.get("maestro")
    corners = setup.get("corners")
    if not isinstance(tests, list) or not tests:
        return None, ["saved setup has no readable tests"]
    if not isinstance(maestro, dict):
        return None, ["saved setup lacks a Maestro identity"]
    export_corner = None
    if not isinstance(corners, list) or not corners or not all(isinstance(item, str) for item in corners):
        reasons.append("supported export requires readable saved corners")
    elif len(corners) == 1:
        export_corner = corners[0]
    elif BUILTIN_CORNER in corners:
        # PVT corners are run in Maestro; the exported deck is the nominal one, named explicitly.
        export_corner = BUILTIN_CORNER
    else:
        reasons.append("supported export requires one saved corner, or the {} corner beside PVT corners".format(BUILTIN_CORNER))
    source_designs = [test.get("source_design") for test in tests if isinstance(test, dict)]
    if len(source_designs) != len(tests) or not all(isinstance(item, dict) for item in source_designs):
        reasons.append("each test must expose a source library and cell")
    elif any(item != source_designs[0] for item in source_designs[1:]):
        reasons.append("supported export requires all tests to use one source design")
    simulators = [test.get("simulator") for test in tests if isinstance(test, dict)]
    if len(simulators) != len(tests) or not all(isinstance(item, str) and item for item in simulators):
        reasons.append("each test must expose a simulator")
    elif any(item != simulators[0] for item in simulators[1:]):
        reasons.append("supported export requires one simulator across all tests")
    for test in tests:
        if not isinstance(test, dict):
            continue
        analyses = test.get("enabled_analyses")
        if not isinstance(analyses, list) or len(analyses) != 1:
            reasons.append("test {!r} has more than one enabled analysis".format(test.get("name")))
        for output in test.get("outputs", []):
            if not isinstance(output, dict) or output.get("output_type") not in {"net", "terminal", "point"}:
                reasons.append("test {!r} has an unsupported raw output".format(test.get("name")))
                break
            if not isinstance(output.get("name"), str) or not output["name"]:
                reasons.append("test {!r} has an unnamed saved output".format(test.get("name")))
                break
            field = "expression" if output["output_type"] == "point" else "signal_name"
            if not isinstance(output.get(field), str) or not output[field]:
                reasons.append("test {!r} has an unreadable output {}".format(test.get("name"), output.get("name")))
                break
    if reasons:
        return None, sorted(set(reasons))

    typed_tests = [dict(test) for test in tests]
    common_variables = _common_variables(typed_tests)
    temperatures = [test["simulator_options"].get("temp") for test in typed_tests]
    if all(isinstance(value, str) and value for value in temperatures) and len(set(temperatures)) == 1:
        if "TEMP" in common_variables and common_variables["TEMP"] != temperatures[0]:
            return None, ["design variable TEMP conflicts with the saved simulator temperature"]
        common_variables["TEMP"] = temperatures[0]
    contract_tests: list[dict[str, Any]] = []
    for test in typed_tests:
        variables = {name: value for name, value in test["variables"].items() if common_variables.get(name) != value}
        analysis = test["enabled_analyses"][0]
        contract_tests.append(
            {
                "name": test["name"],
                "analysis": {"name": analysis["name"], "options": analysis["options"]},
                "variables": variables,
                "outputs": test["outputs"],
            }
        )
    source_design = source_designs[0]
    return (
        {
            "schema_version": READBACK_SCHEMA_VERSION,
            "kind": "maestro_saved_setup_export_contract",
            "oa": {"library": source_design["library"], "cell": source_design["cell"]},
            "maestro": {
                "library": maestro["library"],
                "cell": maestro["cell"],
                "view": maestro.get("view", "maestro"),
                "corner": export_corner,
                "simulator": simulators[0],
            },
            "variables": common_variables,
            "tests": contract_tests,
        },
        [],
    )


def build_readback_manifest(
    setup: Mapping[str, Any],
    *,
    bridge: Mapping[str, Any] | None = None,
    source_manifest: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Create the immutable artifact that later operations may trust."""
    fingerprint = setup_sha256(setup)
    contract, unsupported = _execution_contract(setup)
    manifest: dict[str, Any] = {
        "schema_version": READBACK_SCHEMA_VERSION,
        "kind": READBACK_KIND,
        "status": "complete",
        "maestro": setup["maestro"],
        "setup": setup,
        "setup_sha256": fingerprint,
        "execution_contract": {"status": "supported", "contract": contract}
        if contract is not None
        else {"status": "unsupported", "reasons": unsupported},
        "unknown": unsupported,
        "provenance": {"authority": "saved OA Maestro view read through an explicit verified session"},
    }
    if bridge is not None:
        manifest["bridge"] = dict(bridge)
    if source_manifest is not None:
        manifest["provenance"]["creation_manifest"] = dict(source_manifest)
    return manifest


def validate_readback_manifest(manifest: Mapping[str, Any]) -> None:
    """Reject altered, incomplete, or mismatched readback artifacts."""
    if manifest.get("schema_version") != READBACK_SCHEMA_VERSION or manifest.get("kind") != READBACK_KIND:
        raise MaestroReadbackError("unsupported Maestro readback manifest identity")
    if manifest.get("status") != "complete":
        raise MaestroReadbackError("Maestro readback manifest is not complete")
    setup = manifest.get("setup")
    if not isinstance(setup, dict):
        raise MaestroReadbackError("Maestro readback manifest lacks setup data")
    expected = manifest.get("setup_sha256")
    actual = setup_sha256(setup)
    if not isinstance(expected, str) or expected != actual:
        raise MaestroReadbackError("Maestro readback manifest setup_sha256 does not match its setup")
    maestro = manifest.get("maestro")
    if maestro != setup.get("maestro"):
        raise MaestroReadbackError("Maestro readback manifest identity does not match its setup")


def load_readback_manifest(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise MaestroReadbackError("cannot read Maestro readback manifest {}: {}".format(path, error)) from error
    except json.JSONDecodeError as error:
        raise MaestroReadbackError("invalid Maestro readback manifest {}: {}".format(path, error)) from error
    if not isinstance(value, dict):
        raise MaestroReadbackError("Maestro readback manifest must be a JSON object")
    validate_readback_manifest(value)
    return value


def assert_setup_matches_readback(manifest: Mapping[str, Any], setup: Mapping[str, Any]) -> None:
    """Fail closed when a hand edit changed the named saved Maestro view."""
    validate_readback_manifest(manifest)
    expected = str(manifest["setup_sha256"])
    actual = setup_sha256(setup)
    if actual != expected:
        raise MaestroReadbackDriftError(
            "saved Maestro setup differs from readback manifest: expected {}, observed {}".format(expected, actual)
        )


def export_contract_from_readback(manifest: Mapping[str, Any], test_names: set[str] | None = None) -> dict[str, Any]:
    """Return a supported contract, optionally for explicit saved tests only."""
    validate_readback_manifest(manifest)
    execution = manifest.get("execution_contract")
    if test_names is None and (not isinstance(execution, dict) or execution.get("status") != "supported"):
        reasons = execution.get("reasons", []) if isinstance(execution, dict) else []
        raise MaestroReadbackError("saved Maestro setup is not export-contract compatible: {}".format(reasons))
    if test_names is None:
        contract = execution.get("contract")
    else:
        setup = dict(manifest["setup"])
        selected = [test for test in setup["tests"] if test.get("name") in test_names]
        if len(selected) != len(test_names):
            raise MaestroReadbackError("requested saved Maestro test is absent")
        setup["tests"] = selected
        contract, reasons = _execution_contract(setup)
        if reasons:
            raise MaestroReadbackError("selected saved Maestro tests are not export-contract compatible: {}".format(reasons))
    if not isinstance(contract, dict):
        raise MaestroReadbackError("supported readback lacks an export contract")
    return contract
