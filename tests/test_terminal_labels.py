"""Offline checks for project-owned terminal label SKILL builders."""

from __future__ import annotations

import pytest

from codify_virtuoso.cadence.terminal_labels import (
    parse_terminal_direction_output,
    plan_terminal_directions,
    parse_terminal_position_output,
    terminal_figure_read_skill,
    schematic_label_instance_term,
    terminal_direction_read_skill,
    terminal_position_read_skill,
)


def test_auto_direction_selects_the_nearest_symbol_edge() -> None:
    skill = schematic_label_instance_term("X0", "P", "NET")

    assert 'x~>name == "P"' in skill
    assert "rbMasterBBox = when(rbInst dbTransformBBox" in skill
    assert "rbLeft = when(rbCtr && rbMasterBBox" in skill
    assert "rbRight = when(rbCtr && rbMasterBBox" in skill
    assert "rbAutoDirection = when(rbLeft && rbRight && rbBottom && rbTop cond(" in skill
    assert 'rbDirection = rbAutoDirection' in skill
    assert 'rbTermName' not in skill


def test_optional_branch_is_generic_and_electrically_connected() -> None:
    skill = schematic_label_instance_term(
        "X0", "P", "NET", direction="right", branch_direction="down"
    )

    assert 'rbDirection = "right"' in skill
    assert 'rbBranchEnd = cond(("down" == "right"' in skill
    assert "list(rbStubEnd rbBranchEnd)" in skill
    assert "schCreateWireLabel(cv rbLabelWireObj rbLabelPoint" in skill
    assert 'rbFinalDirection = "down"' in skill
    assert '"R90"' in skill


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"direction": "diagonal"}, "direction must be one of"),
        ({"branch_direction": "auto"}, "direction must be one of"),
        ({"extension_length": 0}, "extension_length must be positive"),
        ({"branch_length": 0}, "branch_length must be positive"),
        ({"height": 0}, "height must be positive"),
    ],
)
def test_rejects_invalid_geometry(kwargs: dict[str, object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        schematic_label_instance_term("X0", "P", "NET", **kwargs)


def test_direction_readback_uses_the_same_transformed_symbol_geometry() -> None:
    skill = terminal_direction_read_skill("fixture_lib", "fixture_cell")
    assert "dbTransformPoint(rbLocalCtr rbInst~>transform)" in skill
    assert "dbTransformBBox(rbInst~>master~>bBox rbInst~>transform)" in skill
    assert '"left"' in skill and '"right"' in skill and '"down"' in skill and '"up"' in skill


def test_direction_readback_parser_preserves_all_edge_distances() -> None:
    parsed = parse_terminal_direction_output('(("Q0" "c" (1 2) ((0 0) (2 3)) 1 1 2 1 "up"))')
    assert parsed == [{
        "instance": "Q0", "terminal": "c", "point": ["1", "2"],
        "symbol_bbox": [["0", "0"], ["2", "3"]],
        "left": "1", "right": "1", "bottom": "2", "top": "1", "direction": "up",
    }]


def test_terminal_position_readback_has_no_direction_or_symbol_bbox() -> None:
    skill = terminal_position_read_skill("fixture_lib", "fixture_cell")
    assert "dbTransformPoint(rbLocalCtr rbInst~>transform)" in skill
    assert "dbTransformBBox" not in skill
    assert "rbDirection" not in skill
    assert parse_terminal_position_output('(("Q0" "sx" (1 2)))') == [
        {"instance": "Q0", "terminal": "sx", "point": ["1", "2"]}
    ]


def test_terminal_figure_readback_targets_one_explicit_master_terminal() -> None:
    skill = terminal_figure_read_skill("fixture_lib", "fixture_cell", "X0", "P")
    assert 'x~>name == "X0"' in skill
    assert 'x~>name == "P"' in skill
    assert "foreach(rbFig rbPin~>figs" in skill


def test_pin_cloud_planner_uses_unique_outward_directions() -> None:
    records = [
        {"instance": "X0", "terminal": name, "point": point}
        for name, point in (("L", [-1, 0]), ("R", [1, 0]), ("U", [0, 1]), ("D", [0, -1]))
    ]
    assert plan_terminal_directions(records, {"X0": {"L", "R", "U", "D"}}) == {
        ("X0", "L"): "left", ("X0", "R"): "right",
        ("X0", "U"): "up", ("X0", "D"): "down",
    }


def test_pin_cloud_planner_handles_two_horizontal_pins() -> None:
    records = [
        {"instance": "X0", "terminal": "A", "point": [0, 0]},
        {"instance": "X0", "terminal": "B", "point": [1, 0]},
    ]
    assert plan_terminal_directions(records, {"X0": {"A", "B"}}) == {
        ("X0", "A"): "left", ("X0", "B"): "right",
    }


def test_pin_cloud_planner_uses_a_stable_stub_for_one_terminal() -> None:
    records = [{"instance": "GND0", "terminal": "gnd!", "point": [0, 0]}]
    assert plan_terminal_directions(records, {"GND0": {"gnd!"}}) == {("GND0", "gnd!"): "down"}


def test_pin_cloud_planner_deterministically_expands_multiple_corner_solutions() -> None:
    records = [
        {"instance": "X0", "terminal": name, "point": point}
        for name, point in (("A", [0, 0]), ("B", [1, 0]), ("C", [0, 1]))
    ]
    plan = plan_terminal_directions(records, {"X0": {"A", "B", "C"}})
    assert len(set(plan.values())) == 3


def test_four_terminal_pin_cloud_expands_to_four_separate_sides() -> None:
    records = [
        {"instance": "X0", "terminal": name, "point": point}
        for name, point in (("A", [-1, 0]), ("B", [1, 0]), ("C", [0, -1]), ("D", [0, 1]))
    ]
    plan = plan_terminal_directions(records, {"X0": {"A", "B", "C", "D"}})
    assert set(plan.values()) == {"left", "right", "down", "up"}
