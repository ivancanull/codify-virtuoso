"""Reusable pre-render and saved-OA instance bounding-box clearance gates."""

from __future__ import annotations

from itertools import combinations
import math
from typing import Any, Iterable


_ORIENTATION_MATRICES = {
    "R0": ((1.0, 0.0), (0.0, 1.0)),
    "R90": ((0.0, -1.0), (1.0, 0.0)),
    "R180": ((-1.0, 0.0), (0.0, -1.0)),
    "R270": ((0.0, 1.0), (-1.0, 0.0)),
    "MX": ((1.0, 0.0), (0.0, -1.0)),
    "MY": ((-1.0, 0.0), (0.0, 1.0)),
    "MXR90": ((0.0, 1.0), (1.0, 0.0)),
    "MYR90": ((0.0, -1.0), (-1.0, 0.0)),
}


def _normalized_bbox(raw: Any, *, context: str) -> list[list[float]]:
    if (
        not isinstance(raw, (list, tuple))
        or len(raw) != 2
        or any(not isinstance(point, (list, tuple)) or len(point) != 2 for point in raw)
    ):
        raise ValueError(f"{context} must be [[xmin, ymin], [xmax, ymax]]")
    try:
        x0, y0 = (float(value) for value in raw[0])
        x1, y1 = (float(value) for value in raw[1])
    except (TypeError, ValueError) as error:
        raise ValueError(f"{context} coordinates must be numeric") from error
    if not all(math.isfinite(value) for value in (x0, y0, x1, y1)) or x1 < x0 or y1 < y0:
        raise ValueError(f"{context} must be finite and ordered")
    return [[x0, y0], [x1, y1]]


def union_bboxes(raw_boxes: Iterable[Any], *, context: str) -> list[list[float]]:
    boxes = [_normalized_bbox(raw, context=context) for raw in raw_boxes]
    if not boxes:
        raise ValueError(f"{context} requires at least one selection box")
    return [
        [min(box[0][0] for box in boxes), min(box[0][1] for box in boxes)],
        [max(box[1][0] for box in boxes), max(box[1][1] for box in boxes)],
    ]


def transform_bbox(raw_bbox: Any, xy: Any, orientation: str) -> list[list[float]]:
    """Transform one master-local axis-aligned box into schematic coordinates."""
    bbox = _normalized_bbox(raw_bbox, context="master bbox")
    if orientation not in _ORIENTATION_MATRICES:
        raise ValueError(f"unsupported instance orientation for bbox clearance: {orientation}")
    if not isinstance(xy, (list, tuple)) or len(xy) != 2:
        raise ValueError("instance placement xy must contain two coordinates")
    tx, ty = (float(value) for value in xy)
    matrix = _ORIENTATION_MATRICES[orientation]
    corners = []
    for x in (bbox[0][0], bbox[1][0]):
        for y in (bbox[0][1], bbox[1][1]):
            corners.append(
                (
                    matrix[0][0] * x + matrix[0][1] * y + tx,
                    matrix[1][0] * x + matrix[1][1] * y + ty,
                )
            )
    return [
        [min(point[0] for point in corners), min(point[1] for point in corners)],
        [max(point[0] for point in corners), max(point[1] for point in corners)],
    ]


def placement_clearance_contract(manifest: dict[str, Any]) -> float | None:
    """Return an optional positive manifest-owned schematic-unit clearance."""
    contract = manifest.get("placement_clearance")
    if contract is None:
        return None
    if not isinstance(contract, dict) or set(contract) != {"minimum"}:
        raise ValueError("placement_clearance requires exactly one minimum field")
    minimum = contract["minimum"]
    if isinstance(minimum, bool) or not isinstance(minimum, (int, float)):
        raise ValueError("placement_clearance.minimum must be numeric")
    minimum = float(minimum)
    if not math.isfinite(minimum) or minimum <= 0:
        raise ValueError("placement_clearance.minimum must be positive and finite")
    return minimum


def placed_master_bboxes(
    manifest: dict[str, Any], master_interfaces: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    """Predict visible instance boxes from read-only master selection geometry."""
    placed = []
    for instance in manifest["instances"]:
        key = f"{instance['lib']}/{instance['cell']}/{instance['view']}"
        selection_boxes = master_interfaces[key].get("selection_boxes", [])
        master_bbox = union_bboxes(selection_boxes, context=f"{key} selectionBoxes")
        placement = instance["placement"]
        placed.append(
            {
                "name": instance["name"],
                "bbox": transform_bbox(master_bbox, placement["xy"], placement["orientation"]),
            }
        )
    return placed


def saved_instance_bboxes(readback: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract authoritative boxes from a saved schematic readback."""
    return [
        {
            "name": instance["name"],
            "bbox": _normalized_bbox(instance.get("bBox"), context=f"{instance['name']} saved bBox"),
        }
        for instance in readback["instances"]
    ]


def _axis_aligned_clearance(left: list[list[float]], right: list[list[float]]) -> float:
    x_gap = max(right[0][0] - left[1][0], left[0][0] - right[1][0])
    y_gap = max(right[0][1] - left[1][1], left[0][1] - right[1][1])
    return max(x_gap, y_gap)


def check_placed_bboxes(
    placed: list[dict[str, Any]], *, minimum: float, basis: str
) -> dict[str, Any]:
    """Require every visible pair to be separated on at least one schematic axis."""
    normalized = [
        {"name": item["name"], "bbox": _normalized_bbox(item["bbox"], context=f"{item['name']} bbox")}
        for item in placed
    ]
    if len(normalized) < 2:
        return {
            "status": "passed",
            "basis": basis,
            "required_minimum": minimum,
            "observed_minimum": None,
            "limiting_pair": None,
            "instance_count": len(normalized),
        }
    observations = [
        (_axis_aligned_clearance(left["bbox"], right["bbox"]), left["name"], right["name"])
        for left, right in combinations(normalized, 2)
    ]
    observed, left_name, right_name = min(observations)
    if observed < minimum:
        raise ValueError(
            "instance bounding-box clearance failed for "
            f"{left_name} and {right_name}: required {minimum:g}, observed {observed:g} "
            f"using {basis}"
        )
    return {
        "status": "passed",
        "basis": basis,
        "required_minimum": minimum,
        "observed_minimum": observed,
        "limiting_pair": [left_name, right_name],
        "instance_count": len(normalized),
    }
