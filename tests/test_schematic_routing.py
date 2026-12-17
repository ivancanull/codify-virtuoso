from __future__ import annotations

import pytest

from codify_virtuoso.cadence.schematic_routing import (
    GRID,
    _different_net_contact,
    classify_nets,
    plan_hybrid_routes,
    routing_mode,
    schematic_create_routed_wire,
    terminal_outward_direction,
)


def _manifest() -> dict[str, object]:
    return {
        "nets": {"direct": {}, "port": {}, "fanout": {}, "loop": {}, "bus<0:1>": {}},
        "ports": {"port": {"net": "port"}},
        "instances": [
            {"name": "A", "terms": {"x": "direct", "p": "port", "f": "fanout", "l0": "loop", "l1": "loop", "b": "bus<0:1>"}},
            {"name": "B", "terms": {"x": "direct", "f": "fanout", "b": "bus<0:1>"}},
            {"name": "C", "terms": {"f": "fanout"}},
        ],
    }


def test_routing_mode_defaults_to_legacy_stubs() -> None:
    assert routing_mode({}) == "labeled_stubs"
    assert routing_mode({"routing": {"mode": "hybrid"}}) == "hybrid"
    legacy = plan_hybrid_routes(_manifest(), {})
    assert legacy["mode"] == "labeled_stubs"
    assert all(route["status"] == "labeled_stubs" for route in legacy["routes"])


def test_explicit_labeled_stubs_matches_missing_routing_contract() -> None:
    implicit = _manifest()
    explicit = {**implicit, "routing": {"mode": "labeled_stubs"}}

    assert plan_hybrid_routes(implicit, {}) == plan_hybrid_routes(explicit, {})


def test_classifies_direct_ports_fanout_bundles_and_same_instance_loops() -> None:
    result = {item["net"]: item for item in classify_nets(_manifest())}
    assert result["direct"]["policy"] == "direct_candidate"
    assert result["port"]["reason"] == "top_level_port_attached"
    assert result["fanout"]["reason"] == "endpoint_count_not_two"
    assert result["bus<0:1>"]["reason"] == "bundle_or_repetition"
    assert result["loop"]["reason"] == "same_instance_loop"


def test_routes_deterministically_around_an_obstacle() -> None:
    manifest = {
        "routing": {"mode": "hybrid"}, "nets": {"n": {}}, "ports": {},
        "instances": [
            {"name": "A", "terms": {"x": "n"}},
            {"name": "B", "terms": {"x": "n"}},
            {"name": "OBS", "terms": {}},
        ],
    }
    geometry = {
        "instances": [
            {"name": "A", "bbox": [[-1.0, -0.5], [0.0, 0.5]]},
            {"name": "B", "bbox": [[4.0, -0.5], [5.0, 0.5]]},
            {"name": "OBS", "bbox": [[1.5, -1.0], [2.5, 1.0]]},
        ],
        "terminal_anchors": [
            {"instance": "A", "terminal": "x", "point": [0.0, 0.0]},
            {"instance": "B", "terminal": "x", "point": [4.0, 0.0]},
        ],
    }
    first = plan_hybrid_routes(manifest, geometry)
    second = plan_hybrid_routes(manifest, geometry)
    assert first == second
    assert first["metrics"]["direct_net_count"] == 1
    assert first["routes"][0]["status"] == "direct"
    assert len(first["routes"][0]["points"]) >= 4


def test_missing_eligible_anchor_is_a_hard_failure() -> None:
    manifest = {
        "routing": {"mode": "hybrid"}, "nets": {"n": {}}, "ports": {},
        "instances": [{"name": "A", "terms": {"x": "n"}}, {"name": "B", "terms": {"x": "n"}}],
    }
    geometry = {"instances": [], "terminal_anchors": []}
    with pytest.raises(ValueError, match="missing routed terminal geometry"):
        plan_hybrid_routes(manifest, geometry)


def test_accepts_bridge_numeric_string_terminal_coordinates() -> None:
    manifest = {
        "routing": {"mode": "hybrid"}, "nets": {"n": {}}, "ports": {},
        "instances": [{"name": "A", "terms": {"x": "n"}}, {"name": "B", "terms": {"x": "n"}}],
    }
    geometry = {
        "instances": [
            {"name": "A", "bbox": [[-1, -0.5], [0, 0.5]]},
            {"name": "B", "bbox": [[2, -0.5], [3, 0.5]]},
        ],
        "terminal_anchors": [
            {"instance": "A", "terminal": "x", "point": ["0.0", "0.0"]},
            {"instance": "B", "terminal": "x", "point": ["2.0", "0.0"]},
        ],
    }
    assert plan_hybrid_routes(manifest, geometry)["metrics"]["direct_net_count"] == 1


def test_direct_wire_resolves_exact_endpoints_inside_skill() -> None:
    skill = schematic_create_routed_wire({
        "net": "n",
        "instance_endpoints": [{"instance": "A", "terminal": "PLUS"}, {"instance": "B", "terminal": "MINUS"}],
        "points": [[0.0625, 0.0], [1.0625, 0.0], [2.0625, 0.0]],
    })
    assert 'x~>name == "A"' in skill and 'x~>name == "B"' in skill
    assert 'x~>name == "PLUS"' in skill and 'x~>name == "MINUS"' in skill
    assert "list(1.0625 0.0000)" in skill
    assert 'list(rbCtrA list(1.0625 0.0000))' in skill
    assert 'list(list(1.0625 0.0000) rbCtrB)' in skill
    assert 'dbCreateNet(cv "n")' in skill
    assert 'dbCreateConnByName(rbNet rbInstA "PLUS")' in skill
    assert 'dbCreateConnByName(rbNet rbInstB "MINUS")' in skill
    assert skill.count('schCreateWire(cv "route" "full"') == 2
    assert 'schCreateWireLabel(cv rbWireObj rbCtrA "n"' in skill
    assert 'schCreateWireLabel(cv rbWireObj list(1.0625 0.0000) "n"' in skill
    assert '"stick" 0.0 nil' in skill


def test_endpoint_lead_uses_explicit_outward_terminal_direction() -> None:
    manifest = {
        "routing": {"mode": "hybrid"}, "nets": {"n": {}}, "ports": {},
        "instances": [{"name": "A", "terms": {"x": "n"}}, {"name": "B", "terms": {"x": "n"}}],
    }
    geometry = {
        "instances": [
            {"name": "A", "bbox": [[0, 0], [2, 2]]},
            {"name": "B", "bbox": [[5, 0], [7, 2]]},
        ],
        "terminal_anchors": [
            {"instance": "A", "terminal": "x", "point": [1, 1], "direction": "up"},
            {"instance": "B", "terminal": "x", "point": [6, 1], "direction": "down"},
        ],
    }
    points = plan_hybrid_routes(manifest, geometry)["routes"][0]["points"]
    assert points[1] == [1.0, 2.125]
    assert points[-2] == [6.0, -0.125]


def test_outward_direction_uses_nearest_actual_symbol_edge() -> None:
    box = [[17.85, -0.8125], [19.925, -0.025]]

    assert terminal_outward_direction((17.875, -0.5625), box) == "left"


def test_route_points_are_snapped_to_the_schematic_grid() -> None:
    manifest = {
        "routing": {"mode": "hybrid"}, "nets": {"n": {}}, "ports": {},
        "instances": [{"name": "A", "terms": {"x": "n"}}, {"name": "B", "terms": {"x": "n"}}],
    }
    geometry = {
        "instances": [
            {"name": "A", "bbox": [[-1.0, -0.5], [0.0, 0.5]]},
            {"name": "B", "bbox": [[2.0, -0.5], [3.0, 0.5]]},
        ],
        "terminal_anchors": [
            {"instance": "A", "terminal": "x", "point": [0.0, 0.0], "direction": "right"},
            {"instance": "B", "terminal": "x", "point": [2.0, 0.0], "direction": "left"},
        ],
    }
    points = plan_hybrid_routes(manifest, geometry)["routes"][0]["points"]

    assert all(round(value / GRID) * GRID == value for point in points for value in point)


def test_non_grid_symbol_bbox_lead_snaps_outward_not_into_clearance_box() -> None:
    manifest = {
        "routing": {"mode": "hybrid"}, "nets": {"n": {}}, "ports": {},
        "instances": [{"name": "A", "terms": {"x": "n"}}, {"name": "B", "terms": {"x": "n"}}],
    }
    geometry = {
        "instances": [
            {"name": "A", "bbox": [[-1.01, -0.51], [0.01, 0.51]]},
            {"name": "B", "bbox": [[3.99, -0.51], [5.01, 0.51]]},
        ],
        "terminal_anchors": [
            {"instance": "A", "terminal": "x", "point": [0.0, 0.0], "direction": "right"},
            {"instance": "B", "terminal": "x", "point": [4.0, 0.0], "direction": "left"},
        ],
    }

    points = plan_hybrid_routes(manifest, geometry)["routes"][0]["points"]

    assert points[1][0] >= 0.01 + 0.125
    assert points[-2][0] <= 3.99 - 0.125


def test_perpendicular_crossings_are_allowed_but_ambiguous_contacts_are_not() -> None:
    assert _different_net_contact(((0, 0), (2, 0)), ((1, -1), (1, 1))) == "perpendicular_crossing"
    assert _different_net_contact(((0, 0), (2, 0)), ((2, -1), (2, 1))) == "ambiguous_endpoint_contact"
    assert _different_net_contact(((0, 0), (2, 0)), ((1, 0), (3, 0))) == "collinear_overlap"


def test_fails_when_an_outward_lead_is_blocked_by_another_symbol() -> None:
    manifest = {
        "routing": {"mode": "hybrid"}, "nets": {"n": {}}, "ports": {},
        "instances": [
            {"name": "A", "terms": {"x": "n"}},
            {"name": "B", "terms": {"x": "n"}},
            {"name": "BLOCK", "terms": {}},
        ],
    }
    geometry = {
        "instances": [
            {"name": "A", "bbox": [[0, 0], [2, 2]]},
            {"name": "B", "bbox": [[6, 0], [8, 2]]},
            {"name": "BLOCK", "bbox": [[0.75, 2.0], [1.25, 3.0]]},
        ],
        "terminal_anchors": [
            {"instance": "A", "terminal": "x", "point": [1, 1], "direction": "up"},
            {"instance": "B", "terminal": "x", "point": [7, 1], "direction": "right"},
        ],
    }

    with pytest.raises(ValueError, match="no symbol-safe outward start lead"):
        plan_hybrid_routes(manifest, geometry)


def test_direct_route_avoids_future_labeled_stub_t_contact() -> None:
    manifest = {
        "routing": {"mode": "hybrid"}, "nets": {"direct": {}, "stub": {}}, "ports": {},
        "instances": [
            {"name": "A", "terms": {"x": "direct"}},
            {"name": "B", "terms": {"x": "direct"}},
            {"name": "C", "terms": {"x": "stub"}},
        ],
    }
    geometry = {
        "instances": [
            {"name": "A", "bbox": [[-1.0, -0.5], [0.0, 0.5]]},
            {"name": "B", "bbox": [[4.0, -0.5], [5.0, 0.5]]},
            {"name": "C", "bbox": [[1.75, -1.0], [2.25, -0.5]]},
        ],
        "terminal_anchors": [
            {"instance": "A", "terminal": "x", "point": [0.0, 0.0], "direction": "right"},
            {"instance": "B", "terminal": "x", "point": [4.0, 0.0], "direction": "left"},
            {
                "instance": "C", "terminal": "x", "point": [2.0, -0.5],
                "direction": "up", "stub_direction": "up",
            },
        ],
    }

    result = plan_hybrid_routes(manifest, geometry)
    direct = next(route for route in result["routes"] if route["status"] == "direct")
    stub = ((2.0, -0.5), (2.0, 0.0))

    assert result["metrics"]["fixed_stub_segment_count"] == 1
    assert all(
        _different_net_contact(segment, stub) not in {"collinear_overlap", "ambiguous_endpoint_contact"}
        for segment in zip(map(tuple, direct["points"]), map(tuple, direct["points"][1:]))
    )


def test_rejects_ambiguous_contacts_between_fixed_labeled_stubs() -> None:
    manifest = {
        "routing": {"mode": "hybrid"}, "nets": {"left": {}, "right": {}}, "ports": {},
        "instances": [
            {"name": "A", "terms": {"x": "left"}},
            {"name": "B", "terms": {"x": "right"}},
        ],
    }
    geometry = {
        "instances": [
            {"name": "A", "bbox": [[-1.0, -0.5], [0.0, 0.5]]},
            {"name": "B", "bbox": [[1.0, -0.5], [2.0, 0.5]]},
        ],
        "terminal_anchors": [
            {"instance": "A", "terminal": "x", "point": [0.0, 0.0], "stub_direction": "right"},
            {"instance": "B", "terminal": "x", "point": [1.0, 0.0], "stub_direction": "left"},
        ],
    }

    with pytest.raises(ValueError, match="labeled stubs.*ambiguous contact"):
        plan_hybrid_routes(manifest, geometry)
