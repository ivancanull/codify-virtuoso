"""Deterministic graph placement for explicit schematic manifests."""

from __future__ import annotations

import copy
import json
import subprocess
from typing import Any, Iterable

from .placement_clearance import check_placed_bboxes, placed_master_bboxes


GRID = 0.0625


def _snap(value: float) -> float:
    return round(round(float(value) / GRID) * GRID, 10)


def _graphviz_positions(manifest: dict[str, Any], master_interfaces: dict[str, dict[str, Any]]) -> tuple[dict[str, list[float]], str]:
    instances = sorted(manifest["instances"], key=lambda item: (item["placement"]["xy"][0], -item["placement"]["xy"][1], item["name"]))
    identifiers = {instance["name"]: f"n{index}" for index, instance in enumerate(instances)}
    lines = ["graph schematic {", "graph [layout=dot, rankdir=LR, nodesep=0.7, ranksep=1.0, splines=ortho];", "node [shape=box, fixedsize=true];"]
    for instance in instances:
        key = f"{instance['lib']}/{instance['cell']}/{instance['view']}"
        boxes = master_interfaces[key]["selection_boxes"]
        width = max(box[1][0] for box in boxes) - min(box[0][0] for box in boxes)
        height = max(box[1][1] for box in boxes) - min(box[0][1] for box in boxes)
        lines.append(f'{identifiers[instance["name"]]} [width={max(width, 0.5):.6f}, height={max(height, 0.5):.6f}, label="{instance["name"]}"];')
    endpoints: dict[str, list[str]] = {}
    for instance in instances:
        for net in instance["terms"].values():
            endpoints.setdefault(net, []).append(instance["name"])
    for net in sorted(endpoints):
        names = sorted(set(endpoints[net]))
        for left, right in zip(names, names[1:]):
            lines.append(f'{identifiers[left]} -- {identifiers[right]} [weight=2];')
    lines.append("}")
    dot = "\n".join(lines) + "\n"
    completed = subprocess.run(["dot", "-Tplain"], input=dot, text=True, capture_output=True, check=True)
    reverse = {value: key for key, value in identifiers.items()}
    positions: dict[str, list[float]] = {}
    for line in completed.stdout.splitlines():
        fields = line.split()
        if fields and fields[0] == "node":
            positions[reverse[fields[1]]] = [float(fields[2]), float(fields[3])]
    if set(positions) != set(identifiers):
        raise RuntimeError("Graphviz output omitted a schematic instance")
    return positions, dot


def _normalize_anchors(anchors: Iterable[tuple[str, float, float]]) -> dict[str, list[float]]:
    result: dict[str, list[float]] = {}
    for name, x, y in anchors:
        value = [_snap(x), _snap(y)]
        if name in result and result[name] != value:
            raise ValueError(f"conflicting repeated hard anchor for {name}")
        result[name] = value
    return result


def plan_placement(
    manifest: dict[str, Any],
    master_interfaces: dict[str, dict[str, Any]],
    *,
    hard_anchors: Iterable[tuple[str, float, float]] = (),
    minimum_clearance: float = 0.25,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return a new placed manifest and deterministic planning evidence."""
    anchors = _normalize_anchors(hard_anchors)
    names = {item["name"] for item in manifest["instances"]}
    unknown = sorted(set(anchors) - names)
    if unknown:
        raise ValueError(f"hard anchors name unknown instances: {unknown}")
    graph_positions, dot = _graphviz_positions(manifest, master_interfaces)
    source_x = sum(item["placement"]["xy"][0] for item in manifest["instances"]) / len(manifest["instances"])
    source_y = sum(item["placement"]["xy"][1] for item in manifest["instances"]) / len(manifest["instances"])
    graph_x = sum(point[0] for point in graph_positions.values()) / len(graph_positions)
    graph_y = sum(point[1] for point in graph_positions.values()) / len(graph_positions)
    placed = copy.deepcopy(manifest)
    placed["routing"] = {"mode": "hybrid"}
    placed["placement_clearance"] = {"minimum": minimum_clearance}
    for instance in placed["instances"]:
        name = instance["name"]
        if name in anchors:
            xy = anchors[name]
        else:
            xy = [_snap(source_x + 1.5 * (graph_positions[name][0] - graph_x)), _snap(source_y + 1.5 * (graph_positions[name][1] - graph_y))]
        instance["placement"]["xy"] = xy

    # Preserve each source-side port order around the newly placed instance envelope.
    source_boxes = placed_master_bboxes(manifest, master_interfaces)
    placed_boxes = placed_master_bboxes(placed, master_interfaces)
    source_extent = [
        min(item["bbox"][0][0] for item in source_boxes), min(item["bbox"][0][1] for item in source_boxes),
        max(item["bbox"][1][0] for item in source_boxes), max(item["bbox"][1][1] for item in source_boxes),
    ]
    extent = [
        min(item["bbox"][0][0] for item in placed_boxes), min(item["bbox"][0][1] for item in placed_boxes),
        max(item["bbox"][1][0] for item in placed_boxes), max(item["bbox"][1][1] for item in placed_boxes),
    ]
    sides: dict[str, list[tuple[str, dict[str, Any]]]] = {side: [] for side in ("left", "right", "bottom", "top")}
    for name, port in placed["ports"].items():
        x, y = manifest["ports"][name]["placement"]["xy"]
        if x < source_extent[0]:
            side = "left"
        elif x > source_extent[2]:
            side = "right"
        elif y < source_extent[1]:
            side = "bottom"
        elif y > source_extent[3]:
            side = "top"
        else:
            distances = {"left": abs(x-source_extent[0]), "right": abs(x-source_extent[2]), "bottom": abs(y-source_extent[1]), "top": abs(y-source_extent[3])}
            side = min(distances, key=lambda key: (distances[key], key))
        port["placement"]["orientation"] = {"left": "R0", "right": "R180", "bottom": "R90", "top": "R270"}[side]
        sides[side].append((name, port))
    for side, values in sides.items():
        values.sort(key=lambda item: (manifest["ports"][item[0]]["placement"]["xy"][1 if side in {"left", "right"} else 0], item[0]))
        for index, (_, port) in enumerate(values):
            ordered_offset = (index - (len(values) - 1) / 2.0) * 0.875
            if side == "left": port["placement"]["xy"] = [_snap(extent[0]-1.5), _snap((extent[1]+extent[3])/2 + ordered_offset)]
            elif side == "right": port["placement"]["xy"] = [_snap(extent[2]+1.5), _snap((extent[1]+extent[3])/2 + ordered_offset)]
            elif side == "bottom": port["placement"]["xy"] = [_snap((extent[0]+extent[2])/2 + ordered_offset), _snap(extent[1]-1.5)]
            else: port["placement"]["xy"] = [_snap((extent[0]+extent[2])/2 + ordered_offset), _snap(extent[3]+1.5)]
    clearance = check_placed_bboxes(placed_master_bboxes(placed, master_interfaces), minimum=minimum_clearance, basis="transformed_master_selection_bbox")
    evidence = {
        "schema_version": "0.1", "kind": "schematic_graph_placement_plan", "status": "passed",
        "grid": GRID, "graphviz_engine": "dot", "hard_anchors": anchors,
        "minimum_clearance": minimum_clearance, "clearance": clearance,
        "source_positions": {item["name"]: item["placement"]["xy"] for item in manifest["instances"]},
        "placed_positions": {item["name"]: item["placement"]["xy"] for item in placed["instances"]},
        "graphviz_input": dot,
    }
    return placed, evidence


def placement_evidence_json(evidence: dict[str, Any]) -> str:
    return json.dumps(evidence, indent=2, sort_keys=True) + "\n"
