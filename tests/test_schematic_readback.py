"""Offline contracts for OA-authoritative schematic readback manifests."""

from __future__ import annotations

import json

import pytest

from codify_virtuoso.cadence.schematic_readback import (
    SchematicReadbackDriftError,
    assert_saved_schematic_matches_readback,
    build_readback_manifest,
    build_netlist_readback_manifest,
    contract_manifest_from_readback,
    saved_schematic_sha256,
    validate_readback_manifest,
)
from codify_virtuoso.manifest_contract import validate_netlist_manifest


def _saved_schematic(*, include_pin_placement: bool = False) -> dict[str, object]:
    pins: dict[str, dict[str, object]] = {
        "in": {"direction": "input", "numBits": 1},
        "out": {"direction": "output", "numBits": 1},
    }
    if include_pin_placement:
        pins["in"].update({"xy": [-2.0, 0.0], "orient": "R180"})
        pins["out"].update({"xy": [2.0, 0.0], "orient": "R0"})
    return {
        "target": {"library": "fixture_lib", "cell": "fixture_cell", "view": "schematic"},
        "readback": {
            "instances": [
                {
                    "name": "R0",
                    "lib": "analogLib",
                    "cell": "res",
                    "view": "symbol",
                    "xy": [0.0, 0.0],
                    "orient": "R0",
                    "bBox": [[-0.5, -0.25], [0.5, 0.25]],
                    "numInst": 1,
                    "params": {"r": "1k"},
                    "terms": {"PLUS": "in", "MINUS": "out"},
                }
            ],
            "nets": {
                "out": {"connections": ["R0.MINUS"], "numBits": 1, "sigType": "signal", "isGlobal": False},
                "in": {"connections": ["R0.PLUS"], "numBits": 1, "sigType": "signal", "isGlobal": False},
            },
            "pins": pins,
            "notes": [{"text": "Fixture", "xy": [0.0, 1.0], "orient": "R0"}],
        },
        "port_nets": {"in": "in", "out": "out"},
    }


def test_builds_a_hash_bound_concrete_netlist_readback_contract() -> None:
    saved = _saved_schematic()
    readback = build_readback_manifest(saved)

    validate_readback_manifest(readback)
    assert readback["saved_schematic_sha256"] == saved_schematic_sha256(saved)
    assert readback["contracts"]["netlist"]["status"] == "supported"
    assert readback["contracts"]["schematic"] == {
        "status": "unsupported",
        "reasons": [
            "pin 'in' has no saved placement; the current Bridge reader exposes no top-level pin coordinates",
            "pin 'out' has no saved placement; the current Bridge reader exposes no top-level pin coordinates",
        ],
    }
    netlist = contract_manifest_from_readback(readback, level="netlist")
    validate_netlist_manifest(netlist)
    assert netlist["instances"] == [
        {
            "name": "R0",
            "lib": "analogLib",
            "cell": "res",
            "view": "symbol",
            "terms": {"MINUS": "out", "PLUS": "in"},
            "params": {"r": "1k"},
        }
    ]
    assert netlist["variables"] == []


def test_compact_netlist_readback_keeps_connectivity_and_parameters_only() -> None:
    compact = build_netlist_readback_manifest(_saved_schematic())
    assert compact["kind"] == "schematic_netlist_readback_manifest"
    assert compact["ports"] == {
        "in": {"direction": "input", "net": "in"},
        "out": {"direction": "output", "net": "out"},
    }
    assert compact["instances"][0]["parameters"] == {"r": "1k"}
    assert compact["instances"][0]["num_instances"] == 1
    assert compact["concrete_instances"][0]["name"] == "R0"
    assert compact["nets"] == {"in": ["R0.PLUS"], "out": ["R0.MINUS"]}
    text = json.dumps(compact)
    for omitted in ("xy", "orient", "bBox", "notes", "bridge", "contracts", "sha256"):
        assert omitted not in text


def test_compact_readback_expands_numeric_arrays_without_changing_oa_literals() -> None:
    saved = _saved_schematic()
    array = saved["readback"]["instances"][0]
    array["name"] = "R<1:2>"
    array["numInst"] = 2
    array["terms"] = {"PLUS": "in<1:2>", "MINUS": "<*2>out"}
    saved["readback"]["nets"] = {
        "in<1:2>": {"connections": ["R<1:2>.PLUS"], "numBits": 2, "sigType": "signal", "isGlobal": False},
        "out": {"connections": ["R<1:2>.MINUS"], "numBits": 1, "sigType": "signal", "isGlobal": False},
    }
    saved["readback"]["pins"] = {}
    saved["port_nets"] = {}

    compact = build_netlist_readback_manifest(saved)

    assert compact["instances"][0]["name"] == "R<1:2>"
    assert compact["instances"][0]["terms"] == {"MINUS": "<*2>out", "PLUS": "in<1:2>"}
    assert compact["concrete_instances"] == [
        {
            "name": "R<1>", "source_instance": "R<1:2>", "library": "analogLib", "cell": "res", "view": "symbol",
            "terms": {"MINUS": "out", "PLUS": "in<1>"}, "parameters": {"r": "1k"},
        },
        {
            "name": "R<2>", "source_instance": "R<1:2>", "library": "analogLib", "cell": "res", "view": "symbol",
            "terms": {"MINUS": "out", "PLUS": "in<2>"}, "parameters": {"r": "1k"},
        },
    ]


def test_reads_a_named_non_default_schematic_view_as_its_own_identity() -> None:
    saved = _saved_schematic()
    saved["target"]["view"] = "schematic_alt"

    readback = build_readback_manifest(saved)
    compact = build_netlist_readback_manifest(saved)

    validate_readback_manifest(readback)
    assert readback["target"]["view"] == "schematic_alt"
    assert compact["target"]["view"] == "schematic_alt"
    assert readback["saved_schematic_sha256"] != saved_schematic_sha256(_saved_schematic())


def test_saved_state_hash_is_stable_when_oa_collection_order_changes() -> None:
    original = _saved_schematic()
    reordered = _saved_schematic()
    reordered["readback"]["nets"] = {
        "in": reordered["readback"]["nets"]["in"],
        "out": reordered["readback"]["nets"]["out"],
    }
    reordered["port_nets"] = {"out": "out", "in": "in"}

    assert saved_schematic_sha256(original) == saved_schematic_sha256(reordered)


def test_rejects_a_hand_edited_saved_schematic_before_later_use() -> None:
    saved = _saved_schematic()
    readback = build_readback_manifest(saved)
    changed = _saved_schematic()
    changed["readback"]["instances"][0]["params"]["r"] = "2k"

    with pytest.raises(SchematicReadbackDriftError, match="differs"):
        assert_saved_schematic_matches_readback(readback, changed)


def test_marks_incompatible_pin_net_names_as_unsupported_without_rewriting_them() -> None:
    saved = _saved_schematic()
    saved["readback"]["pins"] = {"VIN": {"direction": "input", "numBits": 1}}
    saved["port_nets"] = {"VIN": "in"}

    readback = build_readback_manifest(saved)

    assert readback["contracts"]["netlist"] == {
        "status": "unsupported",
        "reasons": ["pin 'VIN' binds net 'in'; this project requires port and net names to match"],
    }
    with pytest.raises(Exception, match="not netlist-contract compatible"):
        contract_manifest_from_readback(readback, level="netlist")


def test_builds_a_schematic_contract_only_when_port_geometry_is_readable() -> None:
    readback = build_readback_manifest(_saved_schematic(include_pin_placement=True))

    validate_readback_manifest(readback)
    schematic = contract_manifest_from_readback(readback, level="schematic")
    assert schematic["manifest_level"] == "schematic"
    assert schematic["ports"]["in"]["placement"] == {"xy": [-2.0, 0.0], "orientation": "R180"}
