from __future__ import annotations

import copy

from codify_virtuoso.cadence.schematic_placement import GRID, plan_placement


def _fixture() -> tuple[dict, dict]:
    manifest = {
        "nets": {"in": {}, "mid": {}, "out": {}},
        "ports": {
            "in": {"net": "in", "placement": {"xy": [-3.0, 0.0], "orientation": "R0"}},
            "out": {"net": "out", "placement": {"xy": [3.0, 0.0], "orientation": "R180"}},
        },
        "instances": [
            {"name": "A", "lib": "lib", "cell": "res", "view": "symbol", "terms": {"p": "in", "m": "mid"}, "placement": {"xy": [-1.0, 0.0], "orientation": "R0"}},
            {"name": "B", "lib": "lib", "cell": "res", "view": "symbol", "terms": {"p": "mid", "m": "out"}, "placement": {"xy": [1.0, 0.0], "orientation": "R0"}},
        ],
    }
    masters = {"lib/res/symbol": {"selection_boxes": [[[-0.5, -0.25], [0.5, 0.25]]]}}
    return manifest, masters


def test_placement_is_deterministic_grid_snapped_and_preserves_orientations() -> None:
    manifest, masters = _fixture()
    first, evidence = plan_placement(manifest, masters)
    reordered = copy.deepcopy(manifest)
    reordered["instances"].reverse()
    second, _ = plan_placement(reordered, masters)
    assert {item["name"]: item["placement"] for item in first["instances"]} == {item["name"]: item["placement"] for item in second["instances"]}
    assert all(value / GRID == round(value / GRID) for item in first["instances"] for value in item["placement"]["xy"])
    assert all(item["placement"]["orientation"] == "R0" for item in first["instances"])
    assert evidence["clearance"]["status"] == "passed"


def test_repeated_identical_hard_anchor_is_preserved() -> None:
    manifest, masters = _fixture()
    placed, _ = plan_placement(manifest, masters, hard_anchors=[("A", 4.0, 5.0), ("A", 4.0, 5.0)])
    assert next(item for item in placed["instances"] if item["name"] == "A")["placement"]["xy"] == [4.0, 5.0]


def test_ports_preserve_side_order_with_nonoverlapping_stub_rows() -> None:
    manifest, masters = _fixture()
    manifest["ports"]["lower"] = {"net": "in", "placement": {"xy": [-1.6, -0.1], "orientation": "R0"}}
    manifest["ports"]["in"]["placement"]["xy"] = [-1.6, 0.1]
    placed, _ = plan_placement(manifest, masters)
    assert placed["ports"]["lower"]["placement"]["xy"][0] == placed["ports"]["in"]["placement"]["xy"][0]
    assert placed["ports"]["lower"]["placement"]["xy"][1] < placed["ports"]["in"]["placement"]["xy"][1]
    assert placed["ports"]["in"]["placement"]["xy"][1] - placed["ports"]["lower"]["placement"]["xy"][1] >= 0.875
