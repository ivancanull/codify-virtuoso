from __future__ import annotations

import pytest

from codify_virtuoso.cadence.symbol_geometry import (
    compare_terminal_anchors,
    parse_symbol_output,
    transform_point,
)


@pytest.mark.parametrize(("orientation", "expected"), [
    ("R0", [1.0, 2.0]),
    ("R90", [-2.0, 1.0]),
    ("R180", [-1.0, -2.0]),
    ("R270", [2.0, -1.0]),
    ("MY", [-1.0, 2.0]),
    ("MX", [1.0, -2.0]),
    ("MYR90", [-2.0, -1.0]),
    ("MXR90", [2.0, 1.0]),
])
def test_transform_matches_virtuoso_orientations(orientation: str, expected: list[float]) -> None:
    assert transform_point([1.0, 2.0], [0.0, 0.0], orientation) == expected


def test_transform_adds_origin_and_rejects_unknown_orientation() -> None:
    assert transform_point([1.0, 0.0], [10.0, 5.0], "R90") == [10.0, 6.0]
    with pytest.raises(ValueError):
        transform_point([0.0, 0.0], [0.0, 0.0], "R45")


def test_parses_symbol_records() -> None:
    raw = (
        '(("bbox" ((-0.5 -0.5) (0.5 0.5)))'
        ' ("pin" "PLUS" "inputOutput" ((-0.025 0.475) (0.025 0.525)) 1)'
        ' ("points" "line" "device" "drawing" ((0 0.5) (0 0.25)))'
        ' ("box" "rect" "instance" "drawing" ((-0.5 -0.5) (0.5 0.5)))'
        ' ("arc" "device" "drawing" ((-0.1 -0.1) (0.1 0.1)) 0.0 3.14159)'
        ' ("label" "annotate" "drawing7" "cdsName()" (0.1 0) "centerLeft" "R0" 0.0625 "ILLabel"))'
    )
    geometry = parse_symbol_output(raw)
    assert geometry["pins"][0]["center"] == pytest.approx([0.0, 0.5])
    assert [shape["type"] for shape in geometry["shapes"]] == ["line", "rect", "arc"]
    assert geometry["labels"][0]["label_type"] == "ILLabel"


def test_rejects_symbol_without_bbox() -> None:
    with pytest.raises(ValueError):
        parse_symbol_output('(("pin" "A" "input" ((0 0) (0 0)) 1))')


def test_compares_predicted_anchors() -> None:
    symbols = {"L/res/symbol": {"geometry": {"pins": [
        {"terminal": "PLUS", "center": [0.0, 0.5]},
        {"terminal": "MINUS", "center": [0.0, -0.5]},
    ]}}}
    instances = [{"name": "R1", "library": "L", "cell": "res", "view": "symbol", "xy": [2.0, 1.0], "orientation": "R90"}]
    anchors = [
        {"instance": "R1", "terminal": "PLUS", "point": [1.5, 1.0]},
        {"instance": "R1", "terminal": "MINUS", "point": [2.0, 1.0]},
    ]
    result = compare_terminal_anchors(instances, anchors, symbols)
    assert result["status"] == "fail"
    assert [row["status"] for row in result["rows"]] == ["match", "mismatch"]
