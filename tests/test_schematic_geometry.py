from __future__ import annotations

import pytest

from codify_virtuoso.cadence.schematic_geometry import parse_geometry_output, validate_saved_geometry


def test_parses_geometry_records() -> None:
    raw = '(("instance" "R0" "analogLib" "res" "symbol" (0 0) "R0" ((-1 -0.5) (1 0.5))) ("terminal" "R0" "PLUS" (-1 0)) ("port" "IN" "input" (-2 0) ((-2.1 -0.1) (-1.9 0.1)) "IN") ("wire" "IN" ((-2 0) (-1 0))) ("label" "IN" "IN" (-1.5 0) ((-1.6 -0.1) (-1.4 0.1)) 0.0625))'
    geometry = parse_geometry_output(raw)
    assert geometry["instances"][0]["name"] == "R0"
    assert geometry["ports"][0]["net"] == "IN"
    assert validate_saved_geometry(geometry)["wire_count"] == 1


def test_accepts_electrically_separate_perpendicular_crossing() -> None:
    geometry = {"instances": [], "terminal_anchors": [], "ports": [], "labels": [], "wires": [
        {"net": "a", "points": [[0, 0], [2, 0]]},
        {"net": "b", "points": [[1, -1], [1, 1]]},
    ]}
    assert validate_saved_geometry(geometry)["perpendicular_crossing_count"] == 1


@pytest.mark.parametrize("second", [
    {"net": "b", "points": [[2, -1], [2, 1]]},
    {"net": "b", "points": [[1, 0], [3, 0]]},
])
def test_rejects_t_junctions_and_collinear_overlaps(second: dict[str, object]) -> None:
    geometry = {"instances": [], "terminal_anchors": [], "ports": [], "labels": [], "wires": [
        {"net": "a", "points": [[0, 0], [2, 0]]}, second,
    ]}

    with pytest.raises(ValueError, match="ambiguous different-net wire contact"):
        validate_saved_geometry(geometry)


def test_rejects_detached_label() -> None:
    geometry = {"instances": [], "terminal_anchors": [], "ports": [],
        "wires": [{"net": "a", "points": [[0, 0], [1, 0]]}],
        "labels": [{"net": "", "text": "a", "point": [2, 0], "bbox": [[2, 0], [2, 0]], "height": 0.0}]}
    with pytest.raises(ValueError, match="detached wire label"):
        validate_saved_geometry(geometry)


def _direct_geometry(*, wire_net: str = "n", label_height: float = 0.0) -> tuple[dict, dict]:
    route = {
        "net": "n", "status": "direct",
        "instance_endpoints": [
            {"instance": "A", "terminal": "x"}, {"instance": "B", "terminal": "x"},
        ],
        "points": [[0, 0], [1, 0], [2, 0]],
    }
    geometry = {
        "instances": [
            {"name": "A", "bbox": [[-1, -0.5], [0, 0.5]]},
            {"name": "B", "bbox": [[2, -0.5], [3, 0.5]]},
        ],
        "terminal_anchors": [
            {"instance": "A", "terminal": "x", "point": [0, 0]},
            {"instance": "B", "terminal": "x", "point": [2, 0]},
        ],
        "ports": [],
        "wires": [
            {"net": wire_net, "points": [[0, 0], [1, 0]]},
            {"net": wire_net, "points": [[1, 0], [2, 0]]},
        ],
        "labels": [
            {"net": wire_net, "text": wire_net, "point": [0, 0], "bbox": [[0, 0], [0, 0]], "height": label_height},
            {"net": wire_net, "text": wire_net, "point": [1, 0], "bbox": [[1, 0], [1, 0]], "height": label_height},
        ],
    }
    return geometry, {"mode": "hybrid", "routes": [route]}


def test_validates_continuous_direct_route_and_invisible_labels() -> None:
    geometry, route_plan = _direct_geometry()

    result = validate_saved_geometry(geometry, route_plan)

    assert result["direct_net_count"] == 1
    assert result["symbol_intersection_count"] == 0


def test_accepts_oa_merged_collinear_route_legs() -> None:
    geometry, route_plan = _direct_geometry()
    geometry["wires"] = [{"net": "n", "points": [[0, 0], [2, 0]]}]

    assert validate_saved_geometry(geometry, route_plan)["direct_net_count"] == 1


def test_rejects_a_gap_in_saved_direct_route() -> None:
    geometry, route_plan = _direct_geometry()
    geometry["wires"] = [
        {"net": "n", "points": [[0, 0], [0.75, 0]]},
        {"net": "n", "points": [[1, 0], [2, 0]]},
    ]

    with pytest.raises(ValueError, match="missing a saved OA wire leg"):
        validate_saved_geometry(geometry, route_plan)


def test_rejects_visible_direct_connectivity_label() -> None:
    geometry, route_plan = _direct_geometry(label_height=0.0625)

    with pytest.raises(ValueError, match="visible connectivity label"):
        validate_saved_geometry(geometry, route_plan)


def test_rejects_accidental_oa_net_merge() -> None:
    geometry, route_plan = _direct_geometry(wire_net="merged")

    with pytest.raises(ValueError, match="saved on another OA net"):
        validate_saved_geometry(geometry, route_plan)
