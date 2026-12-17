from __future__ import annotations

import pytest

from codify_virtuoso.cadence.placement_clearance import (
    check_placed_bboxes,
    placed_master_bboxes,
    transform_bbox,
)


def test_transforms_master_bbox_to_manifest_placement() -> None:
    assert transform_bbox([[0.0, -1.0], [2.0, 1.0]], [5.0, 3.0], "R90") == [
        [4.0, 3.0],
        [6.0, 5.0],
    ]


def test_rejects_a_pair_below_required_bbox_clearance() -> None:
    placed = [
        {"name": "X0", "bbox": [[0.0, 0.0], [2.0, 1.0]]},
        {"name": "X1", "bbox": [[2.25, 0.0], [4.25, 1.0]]},
    ]

    with pytest.raises(ValueError, match=r"X0 and X1.*required 0.5.*observed 0.25"):
        check_placed_bboxes(placed, minimum=0.5, basis="master_symbol_bbox")


def test_reports_the_limiting_pair_for_valid_placement() -> None:
    placed = [
        {"name": "X0", "bbox": [[0.0, 0.0], [2.0, 1.0]]},
        {"name": "X1", "bbox": [[2.75, 0.0], [4.75, 1.0]]},
        {"name": "X2", "bbox": [[8.0, 0.0], [10.0, 1.0]]},
    ]

    assert check_placed_bboxes(placed, minimum=0.5, basis="saved_instance_bbox") == {
        "status": "passed",
        "basis": "saved_instance_bbox",
        "required_minimum": 0.5,
        "observed_minimum": 0.75,
        "limiting_pair": ["X0", "X1"],
        "instance_count": 3,
    }


def test_builds_preflight_boxes_from_master_selection_geometry() -> None:
    manifest = {
        "instances": [
            {
                "name": "X0",
                "lib": "fixture_lib",
                "cell": "stage",
                "view": "symbol",
                "placement": {"xy": [1.0, 2.0], "orientation": "R0"},
            }
        ]
    }
    interfaces = {
        "fixture_lib/stage/symbol": {
            "selection_boxes": [[[0.0, -0.5], [2.0, 0.5]]],
        }
    }

    assert placed_master_bboxes(manifest, interfaces) == [
        {"name": "X0", "bbox": [[1.0, 1.5], [3.0, 2.5]]}
    ]
