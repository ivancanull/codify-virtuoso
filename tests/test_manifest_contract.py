"""Offline level-specific manifest contract tests."""

from __future__ import annotations

import pytest

from codify_virtuoso.manifest_contract import validate_netlist_manifest


def _manifest() -> dict[str, object]:
    return {
        "schema_version": "0.2",
        "manifest_level": "netlist",
        "nets": {"in": {}, "out": {}},
        "ports": {"in": {"net": "in"}, "out": {"net": "out"}},
        "instances": [{"name": "R0", "terms": {"PLUS": "in", "MINUS": "out"}}],
    }


def test_netlist_requires_pin_names_to_match_bound_net_names() -> None:
    manifest = _manifest()
    validate_netlist_manifest(manifest)

    manifest["ports"]["WRONG"] = manifest["ports"].pop("in")
    with pytest.raises(ValueError, match=r"'WRONG' != 'in'"):
        validate_netlist_manifest(manifest)


def test_netlist_rejects_placement_facts() -> None:
    manifest = _manifest()
    manifest["instances"][0]["placement"] = {"xy": [0.0, 0.0], "orientation": "R0"}

    with pytest.raises(ValueError, match="must not contain placement"):
        validate_netlist_manifest(manifest)


def test_netlist_rejects_instance_name_that_collides_with_an_electrical_net() -> None:
    manifest = _manifest()
    manifest["instances"][0]["name"] = "in"

    with pytest.raises(ValueError, match=r"instance names must not collide with electrical net names: in"):
        validate_netlist_manifest(manifest)
