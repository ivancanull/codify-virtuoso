"""Read and validate explicit saved-OA schematic drawing geometry."""

from __future__ import annotations

from typing import Any

from .device_reader import require_identifier
from .schematic_routing import _different_net_contact, _segments


def geometry_read_skill(library: str, cell: str, view: str = "schematic") -> str:
    """Build a read-only query for boxes, anchors, pins, wires, and labels."""
    library = require_identifier(library, "library")
    cell = require_identifier(cell, "cell")
    return f'''let((cv out pin fig bbox ctr netName)
  cv = dbOpenCellViewByType("{library}" "{cell}" "{view}" "schematic" "r")
  unless(cv error("cannot open saved schematic for geometry readback"))
  out = nil
  foreach(inst cv~>instances
    out = cons(list("instance" inst~>name inst~>libName inst~>cellName inst~>viewName
      inst~>xy inst~>orient inst~>bBox) out)
    foreach(term inst~>master~>terminals
      pin = when(term car(term~>pins))
      fig = when(pin car(pin~>figs))
      bbox = when(fig fig~>bBox)
      ctr = when(bbox dbTransformPoint(list(
        (xCoord(car(bbox)) + xCoord(cadr(bbox))) / 2.0
        (yCoord(car(bbox)) + yCoord(cadr(bbox))) / 2.0) inst~>transform))
      out = cons(list("terminal" inst~>name term~>name ctr) out)))
  foreach(term cv~>terminals
    pin = when(term car(term~>pins))
    fig = when(pin car(pin~>figs))
    bbox = when(fig fig~>bBox)
    ctr = when(bbox list(
      (xCoord(car(bbox)) + xCoord(cadr(bbox))) / 2.0
      (yCoord(car(bbox)) + yCoord(cadr(bbox))) / 2.0))
    out = cons(list("port" term~>name term~>direction ctr bbox
      if(term~>net term~>net~>name "")) out))
  foreach(shape cv~>shapes
    netName = if(shape~>net shape~>net~>name "")
    when(shape~>objType == "line"
      out = cons(list("wire" netName shape~>points) out))
    when(shape~>objType == "label"
      out = cons(list("label" netName if(shape~>theLabel shape~>theLabel "")
        shape~>xy shape~>bBox if(shape~>height shape~>height 0)) out)))
  dbClose(cv)
  reverse(out))'''


def _point(value: Any, context: str) -> list[float]:
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError(f"{context} must be one point")
    return [float(value[0]), float(value[1])]


def _bbox(value: Any, context: str) -> list[list[float]]:
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError(f"{context} must be one bbox")
    return [_point(value[0], context), _point(value[1], context)]


def parse_geometry_output(raw: str) -> dict[str, Any]:
    """Parse the fixed record format returned by :func:`geometry_read_skill`."""
    from virtuoso_bridge.virtuoso.skill_output import parse_sexpr

    parsed = parse_sexpr(raw)
    if not isinstance(parsed, list):
        raise ValueError("schematic geometry response must be a list")
    result: dict[str, list[dict[str, Any]]] = {
        "instances": [], "terminal_anchors": [], "ports": [], "wires": [], "labels": [],
    }
    for row in parsed:
        if not isinstance(row, list) or not row:
            raise ValueError("schematic geometry response contains a malformed record")
        kind = row[0]
        if kind == "instance" and len(row) == 8:
            result["instances"].append({
                "name": str(row[1]), "library": str(row[2]), "cell": str(row[3]),
                "view": str(row[4]), "xy": _point(row[5], "instance xy"),
                "orientation": str(row[6]), "bbox": _bbox(row[7], "instance bbox"),
            })
        elif kind == "terminal" and len(row) == 4:
            result["terminal_anchors"].append({
                "instance": str(row[1]), "terminal": str(row[2]),
                "point": _point(row[3], "terminal anchor"),
            })
        elif kind == "port" and len(row) == 6:
            result["ports"].append({
                "name": str(row[1]), "direction": str(row[2]), "point": _point(row[3], "port point"),
                "bbox": _bbox(row[4], "port bbox"), "net": str(row[5]) if row[5] is not None else "",
            })
        elif kind == "wire" and len(row) == 3:
            result["wires"].append({
                "net": str(row[1]) if row[1] is not None else "",
                "points": [_point(point, "wire point") for point in row[2]],
            })
        elif kind == "label" and len(row) == 6:
            result["labels"].append({
                "net": str(row[1]) if row[1] is not None else "", "text": str(row[2]),
                "point": _point(row[3], "label point"), "bbox": _bbox(row[4], "label bbox"),
                "height": float(row[5]),
            })
        else:
            raise ValueError(f"unexpected schematic geometry record: {row!r}")
    pin_instances = {
        item["name"] for item in result["instances"]
        if item["library"] == "basic" and item["cell"] in {"ipin", "opin", "iopin"}
    }
    result["instances"] = [item for item in result["instances"] if item["name"] not in pin_instances]
    result["terminal_anchors"] = [
        item for item in result["terminal_anchors"] if item["instance"] not in pin_instances
    ]
    for values in result.values():
        values.sort(key=lambda item: tuple(str(value) for value in item.values()))
    return result


def read_schematic_geometry(client: Any, library: str, cell: str, view: str = "schematic") -> dict[str, Any]:
    result = client.execute_skill(geometry_read_skill(library, cell, view), timeout=30)
    if result.errors:
        raise RuntimeError(f"schematic geometry readback failed: {result.errors}")
    return parse_geometry_output(str(result.output or ""))


def _point_on_segment(point: tuple[float, float], segment: tuple[tuple[float, float], tuple[float, float]]) -> bool:
    (x, y), ((x0, y0), (x1, y1)) = point, segment
    return min(x0, x1) <= x <= max(x0, x1) and min(y0, y1) <= y <= max(y0, y1) and (x0 == x1 == x or y0 == y1 == y)


def _same_segment(left: tuple[tuple[float, float], tuple[float, float]], right: tuple[tuple[float, float], tuple[float, float]]) -> bool:
    return left == right or left == (right[1], right[0])


def _segment_crosses_box_interior(
    segment: tuple[tuple[float, float], tuple[float, float]], box: list[list[float]]
) -> bool:
    (x0, y0), (x1, y1) = segment
    bx0, by0 = box[0]
    bx1, by1 = box[1]
    if x0 == x1:
        return bx0 < x0 < bx1 and max(min(y0, y1), by0) < min(max(y0, y1), by1)
    return by0 < y0 < by1 and max(min(x0, x1), bx0) < min(max(x0, x1), bx1)


def _segment_covered(
    expected: tuple[tuple[float, float], tuple[float, float]],
    actual: list[tuple[tuple[float, float], tuple[float, float]]],
) -> bool:
    """Allow OA to merge or split collinear legs while rejecting any gap."""
    (x0, y0), (x1, y1) = expected
    horizontal = y0 == y1
    low, high = sorted((x0, x1) if horizontal else (y0, y1))
    intervals = []
    for (ax0, ay0), (ax1, ay1) in actual:
        if horizontal:
            if ay0 != ay1 or ay0 != y0:
                continue
            left, right = sorted((ax0, ax1))
        else:
            if ax0 != ax1 or ax0 != x0:
                continue
            left, right = sorted((ay0, ay1))
        if right >= low and left <= high:
            intervals.append((max(left, low), min(right, high)))
    cursor = low
    for left, right in sorted(intervals):
        if left > cursor:
            return False
        cursor = max(cursor, right)
        if cursor >= high:
            return True
    return cursor >= high


def validate_saved_geometry(
    geometry: dict[str, Any], route_plan: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Validate saved route legs, labels, crossings, and symbol clearance."""
    wires = geometry["wires"]
    segments = [(wire["net"], segment) for wire in wires for segment in _segments([tuple(p) for p in wire["points"]])]
    crossing_count = 0
    for index, (net, segment) in enumerate(segments):
        for other_net, other in segments[index + 1:]:
            if net == other_net:
                continue
            contact = _different_net_contact(segment, other)
            if contact == "perpendicular_crossing":
                crossing_count += 1
            elif contact is not None:
                raise ValueError(f"ambiguous different-net wire contact ({contact}): {net!r} and {other_net!r}")
    for label in geometry["labels"]:
        # Justification offsets a saved label's display xy from its wire.  The
        # OA net slot is the electrical attachment authority, not text geometry.
        if not label["net"] or not any(net == label["net"] for net, _ in segments):
            raise ValueError(f"detached wire label: {label['text']!r}")

    direct_routes = [] if route_plan is None else [
        route for route in route_plan["routes"] if route["status"] == "direct"
    ]
    boxes = {instance["name"]: instance["bbox"] for instance in geometry["instances"]}
    symbol_intersections = 0
    for route in direct_routes:
        points = [tuple(point) for point in route["points"]]
        expected_segments = _segments(points)
        actual_for_net = [segment for net, segment in segments if net == route["net"]]
        for expected in expected_segments:
            if not _segment_covered(expected, actual_for_net):
                conflicting = [
                    net for net in sorted({net for net, _ in segments})
                    if net != route["net"] and _segment_covered(
                        expected, [actual for actual_net, actual in segments if actual_net == net]
                    )
                ]
                if conflicting:
                    raise ValueError(
                        f"direct route {route['net']!r} was saved on another OA net: {sorted(set(conflicting))}"
                    )
                raise ValueError(f"direct route {route['net']!r} is missing a saved OA wire leg: {expected}")
        direct_labels = [label for label in geometry["labels"] if label["net"] == route["net"]]
        if not direct_labels:
            raise ValueError(f"direct route {route['net']!r} has no OA connectivity label")
        if any(label.get("height") != 0.0 for label in direct_labels):
            raise ValueError(f"direct route {route['net']!r} has a visible connectivity label")

        endpoint_instances = [endpoint["instance"] for endpoint in route["instance_endpoints"]]
        allowed_leads = {
            (endpoint_instances[0], expected_segments[0]),
            (endpoint_instances[1], expected_segments[-1]),
        }
        for segment in expected_segments:
            for instance, box in boxes.items():
                if not _segment_crosses_box_interior(segment, box):
                    continue
                if any(instance == owner and _same_segment(segment, lead) for owner, lead in allowed_leads):
                    continue
                symbol_intersections += 1
                raise ValueError(f"direct wire crosses symbol interior: {route['net']} through {instance}")
    return {
        "status": "passed",
        "instance_count": len(geometry["instances"]),
        "port_count": len(geometry["ports"]),
        "wire_count": len(wires),
        "label_count": len(geometry["labels"]),
        "direct_net_count": len(direct_routes),
        "perpendicular_crossing_count": crossing_count,
        "ambiguous_contact_count": 0,
        "symbol_intersection_count": symbol_intersections,
    }
