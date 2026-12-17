"""Offline preflight checks for renderer geometry hazards."""

from __future__ import annotations

import pytest

from codify_virtuoso.cadence import render
from codify_virtuoso.cadence.render import (
    _cdf_params,
    _cdf_values_equivalent,
    _run_checked_schematic_transaction,
    check_netlist_connectivity,
    connection_term_order,
    validate_manifest,
)


def _manifest() -> dict[str, object]:
    return {
        "schema_version": "0.2", "manifest_level": "schematic", "library": "fixture_lib",
        "cell": "fixture_cell", "view": "schematic", "nets": {"n_a": {}, "n_b": {}},
        "variables": [],
        "ports": {
            "n_a": {"net": "n_a", "placement": {"xy": [0.0, 0.0], "orientation": "R0"}},
            "n_b": {"net": "n_b", "placement": {"xy": [0.0, 0.0], "orientation": "R0"}},
        },
        "instances": [{
            "name": "R0", "lib": "fixture_lib", "cell": "fixture_resistor", "view": "symbol",
            "terms": {"PLUS": "n_a", "MINUS": "n_b"}, "params": {},
            "placement": {"xy": [1.0, 0.0], "orientation": "R0"},
        }],
    }


def test_rejects_overlapping_different_net_port_stubs() -> None:
    manifest = _manifest()
    with pytest.raises(ValueError, match=r"n_a \(n_a\) and n_b \(n_b\)"):
        validate_manifest(manifest)


def test_rejects_instance_name_that_collides_with_an_electrical_net() -> None:
    manifest = _manifest()
    manifest["instances"][0]["name"] = "n_a"

    with pytest.raises(ValueError, match=r"instance names must not collide with electrical net names: n_a"):
        validate_manifest(manifest)


def test_accepts_only_unambiguous_k_engineering_canonicalization() -> None:
    assert _cdf_values_equivalent("1k", "1K")
    assert _cdf_values_equivalent("1.0K", "1k")
    assert not _cdf_values_equivalent("1m", "1M")
    assert not _cdf_values_equivalent("1k", "2K")


def test_cdf_parameter_writer_runs_callbacks_before_instance_update() -> None:
    skill = _cdf_params("Q0", {"topology": "CBEBC", "m": {"variable": "Mul"}})

    assert "cdfGetCellCDF" in skill
    assert 'foreach(rbName list("topology" "m")' in skill
    assert "evalstring(rbCallback)" in skill
    assert skill.index("evalstring(rbCallback)") < skill.index("cdfUpdateInstParam(rbInst)")
    assert "rbSaved" in skill


def test_analoglib_parameter_writer_does_not_materialize_cdf_defaults() -> None:
    skill = _cdf_params("V0", {"vdc": "0"}, run_callbacks=False)

    assert 'get(rbCDF "vdc")' in skill
    assert "cdfGetCellCDF" not in skill
    assert "cdfUpdateInstParam" not in skill


def test_reads_standard_spectre_instance_line_for_connectivity() -> None:
    manifest = {
        "instances": [
            {"name": "C_R0", "terms": {"PLUS": "c_plus", "MINUS": "c_minus"}},
        ]
    }

    observed = check_netlist_connectivity(
        "C_R0 (c_plus c_minus) capacitor c=1p\n",
        manifest,
        {"C_R0": ["PLUS", "MINUS"]},
    )

    assert observed == {"C_R0": ["c_plus", "c_minus"]}


def test_reads_the_top_level_instance_when_a_child_reuses_its_name() -> None:
    manifest = {
        "instances": [
            {"name": "C0", "terms": {"PLUS": "fixture_net", "MINUS": "gnd!"}},
        ]
    }
    netlist = """\
subckt child (a b)
C0 (child_net 0) capacitor c=1p
ends child
C0 (fixture_net 0) capacitor c=1u
"""

    observed = check_netlist_connectivity(netlist, manifest, {"C0": ["PLUS", "MINUS"]})

    assert observed == {"C0": ["fixture_net", "0"]}


def test_uses_manifest_order_when_cdf_adds_simulator_only_source_pins() -> None:
    assert connection_term_order(
        ["PLUS", "MINUS"], ["PLUS", "MINUS", "P1", "M1", "P2", "M2"], ["PLUS", "MINUS"]
    ) == ["PLUS", "MINUS"]


def test_uses_manifest_order_when_a_local_symbol_has_no_cdf_term_order() -> None:
    assert connection_term_order(
        ["GND", "IN", "OUT", "Vb1", "Vb2"], [], ["GND", "IN", "OUT", "Vb1", "Vb2"]
    ) == ["GND", "IN", "OUT", "Vb1", "Vb2"]


def test_accepts_manifest_declared_elided_ground_primitive() -> None:
    manifest = {
        "instances": [
            {"name": "GND0", "terms": {"gnd!": "gnd!"}, "spectre_elides": True},
        ]
    }

    observed = check_netlist_connectivity("global 0\n", manifest, {"GND0": ["gnd!"]})

    assert observed == {"GND0": []}


def test_rejects_elided_non_ground_or_parameterized_instance() -> None:
    manifest = _manifest()
    manifest["instances"][0]["spectre_elides"] = True

    with pytest.raises(ValueError, match="spectre_elides only for an unparameterized one-terminal gnd! primitive"):
        validate_manifest(manifest)


def test_rejects_port_name_that_differs_from_its_net_name() -> None:
    manifest = _manifest()
    manifest["ports"]["WRONG"] = manifest["ports"].pop("n_a")

    with pytest.raises(ValueError, match=r"port/pin name must equal its net name: 'WRONG' != 'n_a'"):
        validate_manifest(manifest)


def test_schematic_requires_placement_for_every_instance_and_port() -> None:
    manifest = _manifest()
    del manifest["instances"][0]["placement"]

    with pytest.raises(ValueError, match=r"R0 requires placement.xy and placement.orientation"):
        validate_manifest(manifest)


def test_accepts_positive_manifest_owned_bbox_clearance() -> None:
    manifest = _manifest()
    manifest["ports"]["n_b"]["placement"]["xy"] = [2.0, 0.0]
    manifest["placement_clearance"] = {"minimum": 0.5}

    validate_manifest(manifest)


@pytest.mark.parametrize("contract", [{"minimum": 0}, {"minimum": -0.5}, {"minimum": "0.5"}, {"minimum": 0.5, "unit": "schematic"}])
def test_rejects_invalid_bbox_clearance_contract(contract: dict[str, object]) -> None:
    manifest = _manifest()
    manifest["ports"]["n_b"]["placement"]["xy"] = [2.0, 0.0]
    manifest["placement_clearance"] = contract

    with pytest.raises(ValueError, match="placement_clearance"):
        validate_manifest(manifest)


class _CheckResponse:
    status = "success"
    errors: list[str] = []

    def __init__(self, warnings: list[str]) -> None:
        self.warnings = warnings


class _CheckClient:
    def __init__(self, warnings: list[str]) -> None:
        self.response = _CheckResponse(warnings)
        self.operations: list[str] = []

    def execute_operations(self, operations: list[str], *, timeout: int) -> _CheckResponse:
        self.operations = operations
        assert timeout == 60
        return self.response


class _RecordingCheckClient(_CheckClient):
    def __init__(self, warnings: list[str]) -> None:
        super().__init__(warnings)
        self.calls: list[list[str]] = []

    def execute_operations(self, operations: list[str], *, timeout: int) -> _CheckResponse:
        self.calls.append(list(operations))
        return super().execute_operations(operations, timeout=timeout)


def test_schematic_check_warnings_are_renderer_errors() -> None:
    client = _CheckClient(["pin name collision"])

    with pytest.raises(RuntimeError, match="Cadence schCheck warning"):
        _run_checked_schematic_transaction(client, "testLib", "testCell", "a", ["t"])

    assert any("schCheck(cv)" in operation for operation in client.operations)


def test_schematic_check_without_warnings_records_zero_warning_gate() -> None:
    client = _CheckClient([])

    result = _run_checked_schematic_transaction(client, "testLib", "testCell", "a", ["t"])

    assert result == {
        "check": "schCheck",
        "save": "dbSave",
        "warnings": [],
        "status": "passed",
        "batches": 1,
    }


def test_oversized_transaction_is_split_into_checked_and_saved_batches() -> None:
    """One SKILL file cannot carry a whole extracted view's terminal labels."""
    client = _RecordingCheckClient([])
    commands = [f"c{index}" for index in range(render.MAX_COMMANDS_PER_BATCH * 2 + 1)]

    result = _run_checked_schematic_transaction(client, "testLib", "testCell", "w", commands)

    assert result["batches"] == 3
    assert len(client.calls) == 3
    # Only the first batch may create or truncate the target view.
    assert '"w"' in client.calls[0][0] or "'w'" in client.calls[0][0]
    for call in client.calls[1:]:
        assert '"a"' in call[0] or "'a'" in call[0]
    sent = [command for call in client.calls for command in call[1:-2]]
    assert sent == commands
