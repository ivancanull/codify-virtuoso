from __future__ import annotations

from types import SimpleNamespace

import pytest

from codify_virtuoso.cadence.maestro_multi_analysis import validate_readback_export_contract
from codify_virtuoso.cadence.maestro_readback import (
    MaestroReadbackError,
    MaestroReadbackDriftError,
    assert_setup_matches_readback,
    build_readback_manifest,
    export_contract_from_readback,
    parse_skill_datum,
    read_saved_maestro_setup,
    setup_sha256,
    validate_readback_manifest,
)


def _setup() -> dict[str, object]:
    return {
        "maestro": {"library": "fixture_lib", "cell": "fixture_tb", "view": "maestro"},
        "corners": ["Nominal"],
        "tests": [
            {
                "name": "dc_op",
                "source_design": {"library": "fixture_lib", "cell": "fixture_tb"},
                "simulator": "spectre",
                "enabled_analyses": [{"name": "dc", "options": {"saveOppoint": True}}],
                "variables": {"VDD": "1.2", "AC": "0"},
                "simulator_options": {"temp": "25"},
                "outputs": [{"name": "/OUT", "output_type": "net", "signal_name": "/OUT"}],
            },
            {
                "name": "ac_gain",
                "source_design": {"library": "fixture_lib", "cell": "fixture_tb"},
                "simulator": "spectre",
                "enabled_analyses": [{"name": "ac", "options": {"start": "1", "stop": "10G"}}],
                "variables": {"VDD": "1.2", "AC": "1"},
                "simulator_options": {"temp": "25"},
                "outputs": [{"name": "/OUT", "output_type": "net", "signal_name": "/OUT"}],
            },
        ],
    }


def test_parses_nested_skill_data_without_evaluating_it() -> None:
    assert parse_skill_datum('(("anaName" "dc") ("saveOppoint" t) ("funds" nil))', context="fixture") == [
        ["anaName", "dc"],
        ["saveOppoint", True],
        ["funds", None],
    ]


def test_readback_manifest_has_stable_fingerprint_and_supported_export_contract() -> None:
    setup = _setup()
    readback = build_readback_manifest(setup)

    validate_readback_manifest(readback)
    assert readback["setup_sha256"] == setup_sha256(setup)
    contract = export_contract_from_readback(readback)
    validate_readback_export_contract(contract)
    assert contract["variables"] == {"TEMP": "25", "VDD": "1.2"}
    assert contract["tests"][1]["variables"] == {"AC": "1"}


def test_readback_gate_rejects_a_hand_edited_setup() -> None:
    setup = _setup()
    readback = build_readback_manifest(setup)
    changed = _setup()
    changed["tests"][1]["variables"]["AC"] = "0"

    with pytest.raises(MaestroReadbackDriftError, match="differs"):
        assert_setup_matches_readback(readback, changed)


class _ReaderClient:
    def execute_skill(self, skill: str, *, timeout: int) -> SimpleNamespace:
        if skill.startswith("maeGetSetup") and "typeName" not in skill:
            return SimpleNamespace(output='("dc_op")', errors=[])
        if "typeName \"corners\"" in skill:
            return SimpleNamespace(output='("Nominal")', errors=[])
        if skill.startswith("maeGetEnabledAnalysis"):
            return SimpleNamespace(output='("dc")', errors=[])
        if skill.startswith("maeGetAnalysis"):
            return SimpleNamespace(output='(("anaName" "dc") ("saveOppoint" t))', errors=[])
        if skill.startswith("maeGetEnvOption"):
            if '"simExecName"' in skill:
                return SimpleNamespace(output='"spectre"', errors=[])
            if '"lib"' in skill:
                return SimpleNamespace(output='"fixture_lib"', errors=[])
            if '"cell"' in skill:
                return SimpleNamespace(output='"fixture_tb"', errors=[])
        if skill.startswith("maeGetSimOption"):
            return SimpleNamespace(output='(("temp" "25"))', errors=[])
        if skill.startswith("let((testSession)"):
            return SimpleNamespace(output='(("VDD" "1.2"))', errors=[])
        if skill.startswith("mapcar(lambda"):
            return SimpleNamespace(output='(("/OUT" net "/OUT" nil))', errors=[])
        raise AssertionError(skill)


class _NilSourceDesignReaderClient(_ReaderClient):
    def execute_skill(self, skill: str, *, timeout: int) -> SimpleNamespace:
        if skill.startswith("maeGetEnvOption") and ('"lib"' in skill or '"cell"' in skill):
            return SimpleNamespace(output="nil", errors=[])
        return super().execute_skill(skill, timeout=timeout)


class _PartialSourceDesignReaderClient(_ReaderClient):
    def execute_skill(self, skill: str, *, timeout: int) -> SimpleNamespace:
        if skill.startswith("maeGetEnvOption") and '"lib"' in skill:
            return SimpleNamespace(output="nil", errors=[])
        return super().execute_skill(skill, timeout=timeout)


class _PointOutputReaderClient(_ReaderClient):
    def execute_skill(self, skill: str, *, timeout: int) -> SimpleNamespace:
        if skill.startswith("mapcar(lambda"):
            assert 'sprintf(nil "%L" o~>expression)' in skill
            return SimpleNamespace(output='(("S11" nil nil "sp(1 1 ?result \\"sp\\")"))', errors=[])
        return super().execute_skill(skill, timeout=timeout)


def test_reads_typed_saved_setup_from_documented_queries() -> None:
    setup = read_saved_maestro_setup(_ReaderClient(), "fixture_lib", "fixture_tb", session="fnxSession1")

    assert setup["corners"] == ["Nominal"]
    assert setup["tests"][0]["enabled_analyses"] == [{"name": "dc", "options": {"saveOppoint": True}}]
    assert setup["tests"][0]["variables"] == {"VDD": "1.2"}
    assert setup["tests"][0]["outputs"] == [{"name": "/OUT", "output_type": "net", "signal_name": "/OUT"}]


def test_serializes_and_normalizes_a_native_calculator_output() -> None:
    setup = read_saved_maestro_setup(_PointOutputReaderClient(), "fixture_lib", "fixture_tb", session="fnxSession1")

    assert setup["tests"][0]["outputs"] == [
        {"name": "S11", "output_type": "point", "expression": 'sp(1 1 ?result "sp")'}
    ]


def test_uses_explicit_target_without_querying_unsupported_source_options() -> None:
    setup = read_saved_maestro_setup(
        _NilSourceDesignReaderClient(), "fixture_lib", "fixture_tb", session="fnxSession1"
    )

    assert setup["tests"][0]["source_design"] == {"library": "fixture_lib", "cell": "fixture_tb"}
    assert setup["tests"][0]["source_design_provenance"] == {
        "kind": "explicit_named_maestro_target_fallback",
        "reason": "ICADVM20.1 does not expose per-test lib/cell environment options",
        "target": {"library": "fixture_lib", "cell": "fixture_tb"},
    }
    setup = read_saved_maestro_setup(
        _PartialSourceDesignReaderClient(), "fixture_lib", "fixture_tb", session="fnxSession1"
    )
    assert setup["tests"][0]["source_design"] == {"library": "fixture_lib", "cell": "fixture_tb"}
