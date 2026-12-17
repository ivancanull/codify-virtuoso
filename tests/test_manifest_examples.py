"""Protect synthetic manifest fixtures against interface drift."""

from __future__ import annotations


INTERFACES = {
    ("fixture_lib", "fixture_resistor", "symbol"): ({"PLUS", "MINUS"}, {"resistance"}),
    ("fixture_lib", "fixture_supply", "symbol"): ({"PLUS", "MINUS"}, {"dc"}),
}


def test_synthetic_example_references_declared_interfaces() -> None:
    manifest = {
        "nets": {"in": {}, "out": {}, "gnd": {}},
        "variables": ["R_VALUE"],
        "ports": {"in": {"net": "in"}, "out": {"net": "out"}},
        "instances": [
            {
                "lib": "fixture_lib",
                "cell": "fixture_resistor",
                "view": "symbol",
                "terms": {"PLUS": "in", "MINUS": "out"},
                "params": {"resistance": {"variable": "R_VALUE"}},
            },
            {
                "lib": "fixture_lib",
                "cell": "fixture_supply",
                "view": "symbol",
                "terms": {"PLUS": "out", "MINUS": "gnd"},
                "params": {"dc": "1.0"},
            },
        ],
    }
    nets = set(manifest["nets"])
    variables = set(manifest["variables"])
    assert {record["net"] for record in manifest["ports"].values()} <= nets
    for instance in manifest["instances"]:
        terminals, parameters = INTERFACES[(instance["lib"], instance["cell"], instance["view"])]
        assert set(instance["terms"]) <= terminals
        assert set(instance["params"]) <= parameters
        assert set(instance["terms"].values()) <= nets
        for binding in instance["params"].values():
            if isinstance(binding, dict):
                assert binding.keys() == {"variable"}
                assert binding["variable"] in variables
