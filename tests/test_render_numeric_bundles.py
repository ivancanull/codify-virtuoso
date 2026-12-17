"""Numeric OA bundle validation and Spectre expansion checks."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from codify_virtuoso.cadence.render import (
    check_netlist_connectivity,
    elaborate_structural_manifest,
    expand_numeric_bundle,
    validate_manifest,
    validate_structural_manifest,
)


def _manifest() -> dict[str, object]:
    common = {
        "lib": "fixture_lib", "cell": "stage", "view": "symbol", "params": {},
        "spectre_term_order": ["GND", "IN_L", "IN_R", "OUT_L", "OUT_R", "VB1", "VB2"],
    }
    return {
        "schema_version": "0.2", "manifest_level": "schematic", "library": "fixture_lib",
        "cell": "fixture_array", "view": "schematic", "variables": [],
        "nets": {
            "GND": {}, "VB1": {}, "VB2": {}, "IN_L": {}, "IN_R": {}, "OUT_L": {}, "OUT_R": {},
            "IN_MID<1:7>": {}, "OUT_MID<1:7>": {},
        },
        "ports": {
            name: {
                "net": name, "direction": "inputOutput",
                "placement": {"xy": [-2.0 if index < 4 else 8.0, float(index)], "orientation": "R180"},
            }
            for index, name in enumerate(("GND", "VB1", "VB2", "IN_L", "IN_R", "OUT_L", "OUT_R"))
        },
        "instances": [
            {
                **common, "name": "XSTAGE_FIRST",
                "terms": {"GND": "GND", "IN_L": "IN_L", "IN_R": "IN_MID<1>", "OUT_L": "OUT_L", "OUT_R": "OUT_MID<1>", "VB1": "VB1", "VB2": "VB2"},
                "placement": {"xy": [0.0, 0.0], "orientation": "R0"},
            },
            {
                **common, "name": "XSTAGE_MID<1:6>",
                "terms": {"GND": "<*6>GND", "IN_L": "IN_MID<1:6>", "IN_R": "IN_MID<2:7>", "OUT_L": "OUT_MID<1:6>", "OUT_R": "OUT_MID<2:7>", "VB1": "<*6>VB1", "VB2": "<*6>VB2"},
                "placement": {"xy": [2.0, 0.0], "orientation": "R0"},
            },
            {
                **common, "name": "XSTAGE_LAST",
                "terms": {"GND": "GND", "IN_L": "IN_MID<7>", "IN_R": "IN_R", "OUT_L": "OUT_MID<7>", "OUT_R": "OUT_R", "VB1": "VB1", "VB2": "VB2"},
                "placement": {"xy": [4.0, 0.0], "orientation": "R0"},
            },
        ],
    }


def _symbolic_manifest() -> dict[str, object]:
    manifest = _manifest()
    manifest["structural_parameters"] = {"N": {"type": "integer", "minimum": 3}}
    manifest["nets"]["IN_MID<1:N-1>"] = manifest["nets"].pop("IN_MID<1:7>")
    manifest["nets"]["OUT_MID<1:N-1>"] = manifest["nets"].pop("OUT_MID<1:7>")
    middle = manifest["instances"][1]
    middle["name"] = "XSTAGE_MID<1:N-2>"
    middle["terms"] = {
        "GND": "<*(N-2)>GND", "IN_L": "IN_MID<1:N-2>", "IN_R": "IN_MID<2:N-1>",
        "OUT_L": "OUT_MID<1:N-2>", "OUT_R": "OUT_MID<2:N-1>",
        "VB1": "<*(N-2)>VB1", "VB2": "<*(N-2)>VB2",
    }
    last = manifest["instances"][2]
    last["terms"]["IN_L"] = "IN_MID<N-1>"
    last["terms"]["OUT_L"] = "OUT_MID<N-1>"
    return manifest


def test_numeric_bundles_validate_as_concrete_connectivity() -> None:
    validate_manifest(_manifest())
    assert expand_numeric_bundle("IN_MID<1:3>") == ["IN_MID<1>", "IN_MID<2>", "IN_MID<3>"]
    assert expand_numeric_bundle("<*3>GND") == ["GND", "GND", "GND"]


@pytest.mark.parametrize("expression", ["X<N>", "X<1:N-1>", "<*(N-2)>GND"])
def test_symbolic_bundles_are_rejected_deterministically(expression: str) -> None:
    with pytest.raises(ValueError, match="unsupported or symbolic bundle expression"):
        expand_numeric_bundle(expression)


def test_manifest_reports_the_first_symbolic_net_in_declaration_order() -> None:
    manifest = _manifest()
    manifest["nets"]["IN_MID<1:N-1>"] = manifest["nets"].pop("IN_MID<1:7>")
    manifest["nets"]["OUT_MID<1:N-1>"] = manifest["nets"].pop("OUT_MID<1:7>")
    with pytest.raises(ValueError, match=r"IN_MID<1:N-1>$"):
        validate_manifest(manifest)


def test_symbolic_manifest_validates_and_elaborates_for_n8() -> None:
    template = _symbolic_manifest()
    validate_structural_manifest(template)

    elaborated = elaborate_structural_manifest(template, {"N": 8})

    assert "IN_MID<1:7>" in elaborated["nets"]
    assert elaborated["instances"][1]["name"] == "XSTAGE_MID<1:6>"
    assert elaborated["instances"][1]["terms"]["GND"] == "<*6>GND"
    assert elaborated["instances"][2]["terms"]["IN_L"] == "IN_MID<7>"
    assert elaborated["structural_parameter_values"] == {"N": 8}


def test_symbolic_manifest_elaborates_at_minimum_n3() -> None:
    elaborated = elaborate_structural_manifest(_symbolic_manifest(), {"N": 3})
    assert elaborated["instances"][1]["name"] == "XSTAGE_MID<1:1>"
    assert elaborated["instances"][1]["terms"]["VB1"] == "<*1>VB1"
    assert elaborated["instances"][2]["terms"]["OUT_L"] == "OUT_MID<2>"


def test_symbolic_manifest_requires_a_complete_in_range_integer_binding() -> None:
    with pytest.raises(ValueError, match=r"missing=\['N'\]"):
        elaborate_structural_manifest(_symbolic_manifest(), {})
    with pytest.raises(ValueError, match="must be >= 3"):
        elaborate_structural_manifest(_symbolic_manifest(), {"N": 2})
    with pytest.raises(ValueError, match=r"unknown=\['M'\]"):
        elaborate_structural_manifest(_symbolic_manifest(), {"N": 8, "M": 1})


def test_reversed_zero_and_mismatched_bundles_are_rejected() -> None:
    with pytest.raises(ValueError, match="must be ascending"):
        expand_numeric_bundle("X<6:1>")
    with pytest.raises(ValueError, match="must be positive"):
        expand_numeric_bundle("<*0>GND")
    manifest = _manifest()
    manifest["instances"][1]["terms"]["GND"] = "<*5>GND"
    with pytest.raises(ValueError, match="bundle width 6 differs"):
        validate_manifest(manifest)


def test_expanded_spectre_array_lines_return_per_stage_connectivity() -> None:
    manifest = _manifest()
    term_orders = {instance["name"]: instance["spectre_term_order"] for instance in manifest["instances"]}
    middle_lines = []
    for index in range(1, 7):
        first_line = (
            f"XSTAGE_MID\\\\<{index}\\\\> (GND IN_MID\\\\<{index}\\\\> IN_MID\\\\<{index + 1}\\\\> "
            f"OUT_MID\\\\<{index}\\\\> OUT_MID\\\\<{index + 1}\\\\> VB1 \\\\"
        )
        middle_lines.append(first_line + "\n  VB2) stage")
    lines = [
        "XSTAGE_FIRST (GND IN_L IN_MID\\\\<1\\\\> OUT_L OUT_MID\\\\<1\\\\> VB1 VB2) stage",
        *middle_lines,
        "XSTAGE_LAST (GND IN_MID\\\\<7\\\\> IN_R OUT_MID\\\\<7\\\\> OUT_R VB1 VB2) stage",
    ]
    observed = check_netlist_connectivity("\n".join(lines), manifest, term_orders)
    assert list(observed) == ["XSTAGE_FIRST", *[f"XSTAGE_MID<{index}>" for index in range(1, 7)], "XSTAGE_LAST"]
    assert observed["XSTAGE_MID<6>"] == ["GND", "IN_MID<6>", "IN_MID<7>", "OUT_MID<6>", "OUT_MID<7>", "VB1", "VB2"]


def test_offline_netlist_verifier_writes_hash_bound_evidence(tmp_path: Path) -> None:
    manifest_path = tmp_path / "manifest.json"
    netlist_path = tmp_path / "input.scs"
    output_path = tmp_path / "evidence" / "manifest.json"
    manifest_path.write_text(json.dumps(_manifest()), encoding="utf-8")
    netlist_path.write_text(
        "XSTAGE_FIRST (GND IN_L IN_MID\\\\<1\\\\> OUT_L OUT_MID\\\\<1\\\\> VB1 VB2) stage\n"
        + "\n".join(
            f"XSTAGE_MID\\\\<{index}\\\\> (GND IN_MID\\\\<{index}\\\\> IN_MID\\\\<{index + 1}\\\\> OUT_MID\\\\<{index}\\\\> OUT_MID\\\\<{index + 1}\\\\> VB1 VB2) stage"
            for index in range(1, 7)
        )
        + "\nXSTAGE_LAST (GND IN_MID\\\\<7\\\\> IN_R OUT_MID\\\\<7\\\\> OUT_R VB1 VB2) stage\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        [
            sys.executable,
            str(Path(__file__).parents[1] / "scripts/render/verify_schematic_netlist.py"),
            str(manifest_path), str(netlist_path), str(output_path),
            "--processing-revision", "test-revision",
        ],
        check=False, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    evidence = json.loads(output_path.read_text(encoding="utf-8"))
    assert evidence["status"] == "verified"
    assert evidence["concrete_instance_count"] == 8
    assert len(evidence["manifest_sha256"]) == len(evidence["netlist_sha256"]) == 64
    assert evidence["processing_code"]["revision"] == "test-revision"


def _validate_cli(capsys, *argv: str) -> tuple[int, dict]:
    from codify_virtuoso import cli

    code = cli.main(["schematic", "validate", *argv])
    return code, json.loads(capsys.readouterr().out)


def test_renderer_cli_validates_template_and_concrete_structural_binding(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("CODIFY_WORKSPACE", raising=False)
    manifest_path = tmp_path / "template.json"
    manifest_path.write_text(json.dumps(_symbolic_manifest()), encoding="utf-8")

    template_code, template = _validate_cli(capsys, str(manifest_path))
    concrete_code, concrete = _validate_cli(capsys, str(manifest_path), "--structural-parameter", "N=8")

    assert template_code == 0 and template["status"] == "validated_template_dry_run"
    assert concrete_code == 0 and concrete["status"] == "validated_dry_run"
    assert concrete["structural_parameter_values"] == {"N": 8}


def test_renderer_cli_rejects_unbound_create_and_out_of_range_binding_before_bridge(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    from codify_virtuoso.operations import schematic as ops

    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("CODIFY_WORKSPACE", raising=False)
    manifest_path = tmp_path / "template.json"
    manifest_path.write_text(json.dumps(_symbolic_manifest()), encoding="utf-8")

    with pytest.raises(ValueError, match="requires all declared --structural-parameter bindings"):
        ops.render_manifest(None, manifest_path, evidence_dir=tmp_path / "evidence")
    assert not (tmp_path / "evidence").exists()

    code, out_of_range = _validate_cli(capsys, str(manifest_path), "--structural-parameter", "N=2")
    assert code == 1
    assert "structural parameter N must be >= 3" in out_of_range["error"]
