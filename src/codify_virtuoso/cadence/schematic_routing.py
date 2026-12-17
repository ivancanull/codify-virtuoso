"""Pure deterministic hybrid-routing policy for placed schematic manifests."""

from __future__ import annotations

from collections import defaultdict
from heapq import heappop, heappush
from itertools import count
import math
import re
from typing import Any, Iterable


Point = tuple[float, float]
Segment = tuple[Point, Point]
GRID = 0.0625
_BUNDLE = re.compile(r"[<>]")


def _terminal_center_expr(instance: str, terminal: str) -> str:
    from virtuoso_bridge.virtuoso.ops import escape_skill_string

    return (
        "let((rbInst rbTerm rbPin rbFig rbBBox rbCtr) "
        f'rbInst = car(setof(x cv~>instances x~>name == "{escape_skill_string(instance)}")) '
        'unless(rbInst error("instance not found")) '
        f'rbTerm = car(setof(x rbInst~>master~>terminals x~>name == "{escape_skill_string(terminal)}")) '
        'unless(rbTerm error("terminal not found")) '
        "rbPin = car(rbTerm~>pins) rbFig = when(rbPin car(rbPin~>figs)) "
        "rbBBox = when(rbFig dbTransformBBox(rbFig~>bBox rbInst~>transform)) "
        "rbCtr = when(rbBBox list((xCoord(car(rbBBox)) + xCoord(cadr(rbBBox))) / 2.0 "
        "(yCoord(car(rbBBox)) + yCoord(cadr(rbBBox))) / 2.0)) rbCtr)"
    )


def schematic_create_routed_wire(route: dict[str, Any]) -> str:
    """Build one hybrid-only polyline with exact terminal-resolved endpoints."""
    endpoints = route["instance_endpoints"]
    if len(endpoints) != 2 or len(route["points"]) < 2:
        raise ValueError("direct route requires two terminal endpoints and at least two points")
    first, second = endpoints
    from virtuoso_bridge.virtuoso.ops import escape_skill_string
    net = escape_skill_string(route["net"])
    first_instance = escape_skill_string(first["instance"])
    second_instance = escape_skill_string(second["instance"])
    first_terminal = escape_skill_string(first["terminal"])
    second_terminal = escape_skill_string(second["terminal"])
    point_expressions = ["rbCtrA"] + [
        f"list({float(x):.4f} {float(y):.4f})" for x, y in route["points"][1:-1]
    ] + ["rbCtrB"]
    segment_commands = " ".join(
        f'rbWire = schCreateWire(cv "route" "full" list({start} {end}) 0 0 0 nil nil) '
        "rbWireObj = if(listp(rbWire) car(rbWire) rbWire) "
        f'when(rbWireObj schCreateWireLabel(cv rbWireObj {start} "{net}" '
        '"lowerCenter" "R0" "stick" 0.0 nil))'
        for start, end in zip(point_expressions, point_expressions[1:])
    )
    return (
        "let((rbCtrA rbCtrB rbInstA rbInstB rbNet rbWire rbWireObj) "
        f'rbInstA = car(setof(x cv~>instances x~>name == "{first_instance}")) '
        f'rbInstB = car(setof(x cv~>instances x~>name == "{second_instance}")) '
        f'rbNet = car(setof(x cv~>nets x~>name == "{net}")) '
        f'unless(rbNet rbNet = dbCreateNet(cv "{net}")) '
        'unless(rbInstA && rbInstB && rbNet error("direct-route database binding unavailable")) '
        f"rbCtrA = {_terminal_center_expr(first['instance'], first['terminal'])} "
        f"rbCtrB = {_terminal_center_expr(second['instance'], second['terminal'])} "
        "unless(rbCtrA && rbCtrB error(\"direct-route terminal center unavailable\")) "
        f"{segment_commands} "
        f'dbCreateConnByName(rbNet rbInstA "{first_terminal}") '
        f'dbCreateConnByName(rbNet rbInstB "{second_terminal}"))'
    )


def routing_mode(manifest: dict[str, Any]) -> str:
    """Return the schema-0.2 routing mode, preserving legacy all-stub behavior."""
    raw = manifest.get("routing")
    if raw is None:
        return "labeled_stubs"
    if isinstance(raw, dict) and raw.get("mode") == "explicit":
        from .explicit_routing import validate_explicit_routing

        validate_explicit_routing(raw)
        return "explicit"
    if not isinstance(raw, dict) or set(raw) != {"mode"}:
        raise ValueError("routing requires exactly one mode field")
    mode = raw["mode"]
    if mode not in {"labeled_stubs", "hybrid"}:
        raise ValueError("routing.mode must be labeled_stubs, hybrid, or explicit")
    return mode


def classify_nets(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    """Classify literal nets without expanding bundles into direct-route candidates."""
    instance_endpoints: dict[str, list[dict[str, str]]] = defaultdict(list)
    port_endpoints: dict[str, list[str]] = defaultdict(list)
    bundle_nets = {name for name in manifest["nets"] if _BUNDLE.search(name)}
    for instance in manifest["instances"]:
        bundled_instance = bool(_BUNDLE.search(instance["name"]))
        for terminal, net in instance["terms"].items():
            instance_endpoints[net].append({"instance": instance["name"], "terminal": terminal})
            if bundled_instance or _BUNDLE.search(net):
                bundle_nets.add(net)
    for name, port in manifest["ports"].items():
        port_endpoints[port["net"]].append(name)

    classified = []
    for net in sorted(manifest["nets"]):
        endpoints = sorted(instance_endpoints[net], key=lambda item: (item["instance"], item["terminal"]))
        ports = sorted(port_endpoints[net])
        if net in bundle_nets:
            policy, reason = "labeled_stubs", "bundle_or_repetition"
        elif ports:
            policy, reason = "labeled_stubs", "top_level_port_attached"
        elif len(endpoints) != 2:
            policy, reason = "labeled_stubs", "endpoint_count_not_two"
        elif endpoints[0]["instance"] == endpoints[1]["instance"]:
            policy, reason = "labeled_stubs", "same_instance_loop"
        else:
            policy, reason = "direct_candidate", None
        classified.append({
            "net": net,
            "policy": policy,
            "reason": reason,
            "instance_endpoints": endpoints,
            "ports": ports,
        })
    return classified


def _snap(value: float, grid: float = GRID) -> float:
    return round(round(float(value) / grid) * grid, 10)


def _snap_down(value: float, grid: float = GRID) -> float:
    return round(math.floor(float(value) / grid) * grid, 10)


def _snap_up(value: float, grid: float = GRID) -> float:
    return round(math.ceil(float(value) / grid) * grid, 10)


def _inflate(box: list[list[float]], clearance: float) -> tuple[float, float, float, float]:
    return (
        _snap_down(box[0][0] - clearance),
        _snap_down(box[0][1] - clearance),
        _snap_up(box[1][0] + clearance),
        _snap_up(box[1][1] + clearance),
    )


def _inside(point: Point, box: tuple[float, float, float, float], *, strict: bool = True) -> bool:
    x, y = point
    if strict:
        return box[0] < x < box[2] and box[1] < y < box[3]
    return box[0] <= x <= box[2] and box[1] <= y <= box[3]


def _segments(points: Iterable[Point]) -> list[Segment]:
    values = list(points)
    return list(zip(values, values[1:]))


def _orthogonal_intersection(left: Segment, right: Segment) -> bool:
    return _different_net_contact(left, right) is not None


def _different_net_contact(left: Segment, right: Segment) -> str | None:
    """Classify closed contacts; only strict perpendicular crossings are safe."""
    (ax, ay), (bx, by) = left
    (cx, cy), (dx, dy) = right
    if (ax != bx and ay != by) or (cx != dx and cy != dy):
        raise ValueError("routing segments must be orthogonal")
    if (ax, ay) == (bx, by) or (cx, cy) == (dx, dy):
        raise ValueError("routing segments must have nonzero length")
    if ax == bx and cx == dx:
        if ax == cx and max(min(ay, by), min(cy, dy)) <= min(max(ay, by), max(cy, dy)):
            return "collinear_overlap"
        return None
    if ay == by and cy == dy:
        if ay == cy and max(min(ax, bx), min(cx, dx)) <= min(max(ax, bx), max(cx, dx)):
            return "collinear_overlap"
        return None
    if ax == bx:
        point = (ax, cy)
    else:
        point = (cx, ay)
    if not (
        min(ax, bx) <= point[0] <= max(ax, bx)
        and min(ay, by) <= point[1] <= max(ay, by)
        and min(cx, dx) <= point[0] <= max(cx, dx)
        and min(cy, dy) <= point[1] <= max(cy, dy)
    ):
        return None
    if point in {left[0], left[1], right[0], right[1]}:
        return "ambiguous_endpoint_contact"
    return "perpendicular_crossing"


def _segment_clear(
    segment: Segment,
    obstacles: list[tuple[float, float, float, float]],
    occupied: list[Segment],
) -> bool:
    (x0, y0), (x1, y1) = segment
    if x0 != x1 and y0 != y1:
        return False
    for box in obstacles:
        if x0 == x1:
            if box[0] < x0 < box[2] and max(min(y0, y1), box[1]) < min(max(y0, y1), box[3]):
                return False
        elif box[1] < y0 < box[3] and max(min(x0, x1), box[0]) < min(max(x0, x1), box[2]):
            return False
    return not any(
        _different_net_contact(segment, other) in {"collinear_overlap", "ambiguous_endpoint_contact"}
        for other in occupied
    )


def _lead(anchor: Point, box: list[list[float]], clearance: float, direction: str | None = None) -> Point:
    x, y = anchor
    if direction == "left":
        return (_snap_down(box[0][0] - clearance), _snap(y))
    if direction == "right":
        return (_snap_up(box[1][0] + clearance), _snap(y))
    if direction == "down":
        return (_snap(x), _snap_down(box[0][1] - clearance))
    if direction == "up":
        return (_snap(x), _snap_up(box[1][1] + clearance))
    candidates = [
        (abs(x - box[0][0]), (_snap_down(box[0][0] - clearance), _snap(y))),
        (abs(x - box[1][0]), (_snap_up(box[1][0] + clearance), _snap(y))),
        (abs(y - box[0][1]), (_snap(x), _snap_down(box[0][1] - clearance))),
        (abs(y - box[1][1]), (_snap(x), _snap_up(box[1][1] + clearance))),
    ]
    return min(candidates, key=lambda item: (item[0], item[1][0], item[1][1]))[1]


def _stub_endpoint(anchor: Point, direction: str, length: float = 0.5) -> Point:
    offsets = {
        "left": (-length, 0.0),
        "right": (length, 0.0),
        "down": (0.0, -length),
        "up": (0.0, length),
    }
    try:
        dx, dy = offsets[direction]
    except KeyError as error:
        raise ValueError(f"unsupported labeled-stub direction: {direction!r}") from error
    return (_snap(anchor[0] + dx), _snap(anchor[1] + dy))


def terminal_outward_direction(anchor: Point, box: list[list[float]]) -> str:
    """Choose the nearest actual transformed symbol edge deterministically."""
    x, y = (float(value) for value in anchor)
    distances = [
        (abs(x - float(box[0][0])), "left"),
        (abs(x - float(box[1][0])), "right"),
        (abs(y - float(box[0][1])), "down"),
        (abs(y - float(box[1][1])), "up"),
    ]
    return min(distances, key=lambda item: (item[0], ("left", "right", "down", "up").index(item[1])))[1]


def _compress(points: list[Point]) -> list[Point]:
    points = [point for index, point in enumerate(points) if index == 0 or point != points[index - 1]]
    if len(points) < 3:
        return points
    result = [points[0]]
    for index, point in enumerate(points[1:-1], start=1):
        a, b, c = result[-1], point, points[index + 1]
        if (a[0] == b[0] == c[0]) or (a[1] == b[1] == c[1]):
            continue
        result.append(b)
    result.append(points[-1])
    return result


def _orthogonal_path(
    start: Point,
    end: Point,
    obstacles: list[tuple[float, float, float, float]],
    occupied: list[Segment],
) -> list[Point] | None:
    margin = 2.0
    xs = {start[0], end[0], _snap(start[0] - margin), _snap(start[0] + margin), _snap(end[0] - margin), _snap(end[0] + margin)}
    ys = {start[1], end[1], _snap(start[1] - margin), _snap(start[1] + margin), _snap(end[1] - margin), _snap(end[1] + margin)}
    for x0, y0, x1, y1 in obstacles:
        xs.update((_snap(x0), _snap(x1)))
        ys.update((_snap(y0), _snap(y1)))
    nodes = sorted(
        ((x, y) for x in sorted(xs) for y in sorted(ys) if not any(_inside((x, y), box) for box in obstacles)),
        key=lambda point: (point[0], point[1]),
    )
    node_set = set(nodes)
    if start not in node_set or end not in node_set:
        return None
    adjacency: dict[Point, list[Point]] = defaultdict(list)
    for axis in (0, 1):
        groups: dict[float, list[Point]] = defaultdict(list)
        for point in nodes:
            groups[point[1 - axis]].append(point)
        for group in groups.values():
            group.sort(key=lambda point: point[axis])
            for left, right in zip(group, group[1:]):
                if _segment_clear((left, right), obstacles, occupied):
                    adjacency[left].append(right)
                    adjacency[right].append(left)

    queue: list[tuple[float, int, int, tuple[Point, str | None], list[Point]]] = []
    serial = count()
    heappush(queue, (0.0, 0, next(serial), (start, None), [start]))
    best: dict[tuple[Point, str | None], tuple[float, int]] = {}
    while queue:
        length, bends, _, state, path = heappop(queue)
        point, direction = state
        if best.get(state, (math.inf, math.inf)) <= (length, bends):
            continue
        best[state] = (length, bends)
        if point == end:
            return _compress(path)
        for neighbor in sorted(adjacency[point]):
            next_direction = "h" if neighbor[1] == point[1] else "v"
            next_length = length + abs(neighbor[0] - point[0]) + abs(neighbor[1] - point[1])
            next_bends = bends + int(direction is not None and direction != next_direction)
            next_state = (neighbor, next_direction)
            if (next_length, next_bends) < best.get(next_state, (math.inf, math.inf)):
                heappush(queue, (next_length, next_bends, next(serial), next_state, path + [neighbor]))
    return None


def plan_hybrid_routes(
    manifest: dict[str, Any],
    geometry: dict[str, Any],
    *,
    clearance: float = 0.125,
) -> dict[str, Any]:
    """Plan every eligible net or fail before any route is written to OA."""
    classified = classify_nets(manifest)
    if routing_mode(manifest) != "hybrid":
        return {"mode": "labeled_stubs", "routes": [dict(item, status="labeled_stubs") for item in classified]}
    boxes = {
        item["name"]: [[float(value) for value in corner] for corner in item["bbox"]]
        for item in geometry["instances"]
    }
    anchors = {
        (item["instance"], item["terminal"]): (float(item["point"][0]), float(item["point"][1]))
        for item in geometry["terminal_anchors"]
    }
    directions = {
        (item["instance"], item["terminal"]): item.get("direction")
        for item in geometry["terminal_anchors"]
    }
    stub_directions = {
        (item["instance"], item["terminal"]): item.get("stub_direction", item.get("direction"))
        for item in geometry["terminal_anchors"]
    }
    candidates = []
    stubs = []
    for item in classified:
        if item["policy"] != "direct_candidate":
            stubs.append(dict(item, status="labeled_stubs"))
            continue
        try:
            first, second = item["instance_endpoints"]
            start = anchors[(first["instance"], first["terminal"])]
            end = anchors[(second["instance"], second["terminal"])]
            candidates.append((abs(start[0] - end[0]) + abs(start[1] - end[1]), item, start, end))
        except KeyError as error:
            raise ValueError(f"eligible net {item['net']!r} is missing routed terminal geometry: {error}") from error

    fixed_stubs: list[tuple[str, Segment]] = []
    for item in stubs:
        for endpoint in item["instance_endpoints"]:
            key = (endpoint["instance"], endpoint["terminal"])
            try:
                anchor = anchors[key]
                direction = stub_directions[key]
            except KeyError as error:
                raise ValueError(f"labeled-stub net {item['net']!r} is missing terminal geometry: {error}") from error
            if direction is None:
                raise ValueError(f"labeled-stub net {item['net']!r} is missing a terminal direction for {key}")
            fixed_stubs.append((item["net"], (anchor, _stub_endpoint(anchor, direction))))
    for name, port in sorted(manifest["ports"].items()):
        anchor = tuple(float(value) for value in port["placement"]["xy"])
        direction = "left" if port["placement"]["orientation"] == "R0" else "right"
        fixed_stubs.append((port["net"], (anchor, _stub_endpoint(anchor, direction))))

    for index, (net, segment) in enumerate(fixed_stubs):
        for other_net, other_segment in fixed_stubs[index + 1:]:
            if net == other_net:
                continue
            contact = _different_net_contact(segment, other_segment)
            if contact in {"collinear_overlap", "ambiguous_endpoint_contact"}:
                raise ValueError(
                    f"labeled stubs for nets {net!r} {segment!r} and {other_net!r} "
                    f"{other_segment!r} have an ambiguous contact ({contact})"
                )
    prepared = []
    for _, item, start, end in sorted(candidates, key=lambda value: (value[0], value[1]["net"])):
        first, second = item["instance_endpoints"]
        try:
            first_box = boxes[first["instance"]]
            second_box = boxes[second["instance"]]
        except KeyError as error:
            raise ValueError(f"eligible net {item['net']!r} is missing an instance bounding box: {error}") from error
        obstacles = [_inflate(box, clearance) for _, box in sorted(boxes.items())]
        lead_start = _lead(start, first_box, clearance, directions.get((first["instance"], first["terminal"])))
        lead_end = _lead(end, second_box, clearance, directions.get((second["instance"], second["terminal"])))
        if any(_snap(value) != value for point in (start, lead_start, lead_end, end) for value in point):
            raise ValueError(f"eligible net {item['net']!r} has an endpoint off the {GRID:g} schematic grid")
        other_start_boxes = [
            _inflate(box, clearance) for name, box in sorted(boxes.items()) if name != first["instance"]
        ]
        other_end_boxes = [
            _inflate(box, clearance) for name, box in sorted(boxes.items()) if name != second["instance"]
        ]
        if not _segment_clear((start, lead_start), other_start_boxes, []):
            raise ValueError(f"eligible net {item['net']!r} has no symbol-safe outward start lead")
        if not _segment_clear((lead_end, end), other_end_boxes, []):
            raise ValueError(f"eligible net {item['net']!r} has no symbol-safe outward end lead")
        for lead_segment in ((start, lead_start), (lead_end, end)):
            for stub_net, stub_segment in fixed_stubs:
                contact = _different_net_contact(lead_segment, stub_segment)
                if contact in {"collinear_overlap", "ambiguous_endpoint_contact"}:
                    raise ValueError(
                        f"eligible net {item['net']!r} has an ambiguous mandatory lead contact "
                        f"{lead_segment!r} with labeled-stub net {stub_net!r} "
                        f"{stub_segment!r} ({contact})"
                    )
        prepared.append({
            "item": item,
            "start": start,
            "end": end,
            "lead_start": lead_start,
            "lead_end": lead_end,
            "obstacles": obstacles,
            "lead_segments": [(start, lead_start), (lead_end, end)],
        })

    for index, route in enumerate(prepared):
        for other in prepared[index + 1:]:
            for segment in route["lead_segments"]:
                for other_segment in other["lead_segments"]:
                    contact = _different_net_contact(segment, other_segment)
                    if contact in {"collinear_overlap", "ambiguous_endpoint_contact"}:
                        raise ValueError(
                            f"eligible nets {route['item']['net']!r} and {other['item']['net']!r} "
                            f"have ambiguous mandatory leads ({contact})"
                        )

    occupied_middle: list[Segment] = []
    direct = []
    for route_data in prepared:
        item = route_data["item"]
        other_leads = [
            segment
            for other in prepared
            if other is not route_data
            for segment in other["lead_segments"]
        ]
        middle = _orthogonal_path(
            route_data["lead_start"],
            route_data["lead_end"],
            route_data["obstacles"],
            [*occupied_middle, *other_leads, *(segment for _, segment in fixed_stubs)],
        )
        if middle is None:
            raise ValueError(f"eligible net {item['net']!r} has no symbol-safe orthogonal path")
        # Do not compress across either lead boundary: each terminal's outward
        # segment is a required, separately persisted OA wire leg.
        points = [route_data["start"], *middle, route_data["end"]]
        route = dict(item, status="direct", points=[[x, y] for x, y in points])
        direct.append(route)
        occupied_middle.extend(_segments(middle))
    routes = sorted(direct + stubs, key=lambda item: item["net"])
    planned_segments = [
        (item["net"], segment)
        for item in direct
        for segment in _segments([tuple(point) for point in item["points"]])
    ] + fixed_stubs
    return {
        "mode": "hybrid",
        "clearance": clearance,
        "routes": routes,
        "metrics": {
            "direct_net_count": len(direct),
            "stub_net_count": len(stubs),
            "fallback_count": 0,
            "symbol_intersection_count": 0,
            "ambiguous_contact_count": 0,
            "perpendicular_crossing_count": sum(
                left_net != right_net
                and _different_net_contact(left_segment, right_segment) == "perpendicular_crossing"
                for left_index, (left_net, left_segment) in enumerate(planned_segments)
                for right_net, right_segment in planned_segments[left_index + 1:]
            ),
            "fixed_stub_segment_count": len(fixed_stubs),
            "manhattan_length": sum(
                abs(a[0] - b[0]) + abs(a[1] - b[1])
                for item in direct for a, b in _segments([tuple(point) for point in item["points"]])
            ),
            "bend_count": sum(max(0, len(item["points"]) - 2) for item in direct),
        },
    }
