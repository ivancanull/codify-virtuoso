"""Read explicit symbol drawing geometry and place it with Virtuoso orientations."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from .device_reader import require_identifier
from .schematic_geometry import _bbox, _point

# Virtuoso orientation semantics: the mirror is applied before the rotation.
ORIENTATIONS: dict[str, tuple[int, int, int, int]] = {
    "R0": (1, 0, 0, 1),
    "R90": (0, -1, 1, 0),
    "R180": (-1, 0, 0, -1),
    "R270": (0, 1, -1, 0),
    "MY": (-1, 0, 0, 1),
    "MX": (1, 0, 0, -1),
    "MYR90": (0, -1, -1, 0),
    "MXR90": (0, 1, 1, 0),
}


def transform_point(point: list[float], xy: list[float], orientation: str) -> list[float]:
    """Map one symbol-local point into the schematic for an instance placement."""
    if orientation not in ORIENTATIONS:
        raise ValueError(f"unsupported orientation: {orientation}")
    a, b, c, d = ORIENTATIONS[orientation]
    x, y = float(point[0]), float(point[1])
    return [a * x + b * y + float(xy[0]), c * x + d * y + float(xy[1])]


def symbol_read_skill(library: str, cell: str, view: str = "symbol") -> str:
    """Build a read-only query for one symbol's shapes, pins, and box."""
    library = require_identifier(library, "library")
    cell = require_identifier(cell, "cell")
    view = require_identifier(view, "view")
    return f'''let((cv out pin fig kind)
  cv = dbOpenCellViewByType("{library}" "{cell}" "{view}" nil "r")
  unless(cv error("cannot open symbol view for geometry readback"))
  out = list(list("bbox" cv~>bBox))
  foreach(term cv~>terminals
    pin = car(term~>pins)
    fig = when(pin car(pin~>figs))
    out = cons(list("pin" term~>name term~>direction when(fig fig~>bBox) length(term~>pins)) out))
  foreach(shape cv~>shapes
    kind = shape~>objType
    cond(
      (member(kind list("line" "polygon" "path"))
        out = cons(list("points" kind shape~>layerName shape~>purpose shape~>points) out))
      (member(kind list("rect" "ellipse"))
        out = cons(list("box" kind shape~>layerName shape~>purpose shape~>bBox) out))
      ((kind == "arc")
        out = cons(list("arc" shape~>layerName shape~>purpose shape~>ellipseBBox
          shape~>startAngle shape~>stopAngle) out))
      ((kind == "label")
        out = cons(list("label" shape~>layerName shape~>purpose shape~>theLabel shape~>xy
          shape~>justify shape~>orient shape~>height shape~>labelType) out))
      ((kind == "textDisplay")
        out = cons(list("textDisplay" shape~>layerName shape~>purpose shape~>xy
          shape~>justify shape~>orient shape~>height) out))
      (t out = cons(list("other" kind shape~>layerName shape~>purpose shape~>bBox) out))))
  dbClose(cv)
  reverse(out))'''


def _text(value: Any) -> str:
    return "" if value is None else str(value)


def parse_symbol_output(raw: str) -> dict[str, Any]:
    """Parse the fixed record format returned by :func:`symbol_read_skill`."""
    from virtuoso_bridge.virtuoso.skill_output import parse_sexpr

    parsed = parse_sexpr(raw)
    if not isinstance(parsed, list):
        raise ValueError("symbol geometry response must be a list")
    result: dict[str, Any] = {"bbox": None, "pins": [], "shapes": [], "labels": [], "text_displays": []}
    for row in parsed:
        if not isinstance(row, list) or not row:
            raise ValueError("symbol geometry response contains a malformed record")
        kind = row[0]
        if kind == "bbox" and len(row) == 2:
            result["bbox"] = _bbox(row[1], "symbol bbox")
        elif kind == "pin" and len(row) == 5:
            if row[3] is None:
                raise ValueError(f"terminal {row[1]} has no pin figure")
            box = _bbox(row[3], "pin bbox")
            result["pins"].append({
                "terminal": str(row[1]), "direction": _text(row[2]), "bbox": box,
                "center": [(box[0][0] + box[1][0]) / 2.0, (box[0][1] + box[1][1]) / 2.0],
                "pin_count": int(row[4]),
            })
        elif kind == "points" and len(row) == 5:
            result["shapes"].append({
                "type": str(row[1]), "layer": _text(row[2]), "purpose": _text(row[3]),
                "points": [_point(point, "shape point") for point in row[4]],
            })
        elif kind == "box" and len(row) == 5:
            result["shapes"].append({
                "type": str(row[1]), "layer": _text(row[2]), "purpose": _text(row[3]),
                "bbox": _bbox(row[4], "shape bbox"),
            })
        elif kind == "arc" and len(row) == 6:
            result["shapes"].append({
                "type": "arc", "layer": _text(row[1]), "purpose": _text(row[2]),
                "ellipse_bbox": _bbox(row[3], "arc ellipse bbox"),
                "start_angle": float(row[4]), "stop_angle": float(row[5]),
            })
        elif kind == "label" and len(row) == 9:
            result["labels"].append({
                "layer": _text(row[1]), "purpose": _text(row[2]), "text": _text(row[3]),
                "xy": _point(row[4], "label xy"), "justify": _text(row[5]),
                "orientation": _text(row[6]), "height": float(row[7]), "label_type": _text(row[8]),
            })
        elif kind == "textDisplay" and len(row) == 7:
            result["text_displays"].append({
                "layer": _text(row[1]), "purpose": _text(row[2]), "xy": _point(row[3], "text xy"),
                "justify": _text(row[4]), "orientation": _text(row[5]), "height": float(row[6]),
            })
        elif kind == "other" and len(row) == 5:
            result["shapes"].append({
                "type": str(row[1]), "layer": _text(row[2]), "purpose": _text(row[3]),
                "bbox": _bbox(row[4], "shape bbox") if row[4] is not None else None,
            })
        else:
            raise ValueError(f"unexpected symbol geometry record: {row!r}")
    if result["bbox"] is None:
        raise ValueError("symbol geometry response has no bbox")
    result["pins"].sort(key=lambda item: item["terminal"])
    return result


def read_symbol_geometry(client: Any, library: str, cell: str, view: str = "symbol") -> dict[str, Any]:
    result = client.execute_skill(symbol_read_skill(library, cell, view), timeout=30)
    if result.errors:
        raise RuntimeError(f"symbol geometry readback failed for {library}/{cell}/{view}: {result.errors}")
    geometry = parse_symbol_output(str(result.output or ""))
    content = json.dumps(geometry, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return {
        "source": {"library": library, "cell": cell, "view": view},
        "geometry": geometry,
        "geometry_sha256": hashlib.sha256(content).hexdigest(),
    }


def compare_terminal_anchors(
    instances: list[dict[str, Any]],
    anchors: list[dict[str, Any]],
    symbols: dict[str, dict[str, Any]],
    tolerance: float = 1e-4,
) -> dict[str, Any]:
    """Predict each saved terminal anchor from symbol pins and compare it."""
    placed = {item["name"]: item for item in instances}
    rows: list[dict[str, Any]] = []
    for anchor in anchors:
        instance = placed.get(anchor["instance"])
        if instance is None:
            rows.append({**anchor, "status": "missing_instance"})
            continue
        key = f"{instance['library']}/{instance['cell']}/{instance['view']}"
        pins = {pin["terminal"]: pin for pin in symbols[key]["geometry"]["pins"]}
        pin = pins.get(anchor["terminal"])
        if pin is None:
            rows.append({**anchor, "symbol": key, "status": "missing_pin"})
            continue
        predicted = transform_point(pin["center"], instance["xy"], instance["orientation"])
        error = max(abs(predicted[0] - anchor["point"][0]), abs(predicted[1] - anchor["point"][1]))
        rows.append({
            **anchor, "symbol": key, "orientation": instance["orientation"],
            "predicted": predicted, "error": error,
            "status": "match" if error <= tolerance else "mismatch",
        })
    failed = [row for row in rows if row["status"] != "match"]
    return {
        "status": "pass" if rows and not failed else "fail",
        "tolerance": tolerance,
        "anchor_count": len(rows),
        "failed_count": len(failed),
        "orientations": sorted({row["orientation"] for row in rows if "orientation" in row}),
        "max_error": max((row.get("error", 0.0) for row in rows), default=0.0),
        "rows": rows,
    }
