"""Explicit schematic routing: draw exactly the declared wires and wire labels.

An explicit routing block is produced by a placement-and-routing front end
(for example the schematic canvas). Every wire is a list of on-grid
coordinate points; every label names the wire segment it is attached to.
The renderer draws each segment as given, attaches each label to its segment
object, and afterwards proves the saved OA wires cover exactly the declared
geometry. No stubs or labels are invented.
"""

from __future__ import annotations

from typing import Any

GRID = 0.0625
_JUSTIFY = "lowerCenter"


def _on_grid(value: float) -> bool:
    return abs(value / GRID - round(value / GRID)) < 1e-9


def _point(value: Any, context: str) -> tuple[float, float]:
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError(f"{context} must be [x, y]")
    x, y = float(value[0]), float(value[1])
    if not (_on_grid(x) and _on_grid(y)):
        raise ValueError(f"{context} {value} is not on the {GRID} grid")
    return x, y


def validate_explicit_routing(routing: dict[str, Any]) -> None:
    if set(routing) - {"mode", "wires", "labels"}:
        raise ValueError("explicit routing allows only mode, wires, and labels")
    wires = routing.get("wires")
    if not isinstance(wires, list) or not wires:
        raise ValueError("explicit routing requires a non-empty wires list")
    for index, wire in enumerate(wires):
        points = wire.get("points") if isinstance(wire, dict) else None
        if not isinstance(points, list) or len(points) < 2:
            raise ValueError(f"wire {index} needs at least two points")
        parsed = [_point(p, f"wire {index} point") for p in points]
        for a, b in zip(parsed, parsed[1:]):
            if a == b:
                raise ValueError(f"wire {index} has a zero-length segment")
            if a[0] != b[0] and a[1] != b[1]:
                raise ValueError(f"wire {index} segment {a}->{b} is not orthogonal")
    for index, label in enumerate(routing.get("labels", [])):
        if not isinstance(label, dict) or not label.get("net"):
            raise ValueError(f"label {index} needs a net name")
        w, s = label.get("wire"), label.get("segment")
        if not isinstance(w, int) or not 0 <= w < len(wires):
            raise ValueError(f"label {index} names no declared wire")
        if not isinstance(s, int) or not 0 <= s < len(wires[w]["points"]) - 1:
            raise ValueError(f"label {index} names no segment of wire {w}")
        _point(label.get("xy"), f"label {index} xy")


def explicit_routing_commands(routing: dict[str, Any]) -> list[str]:
    """One self-contained SKILL expression per segment, with its labels attached."""
    from virtuoso_bridge.virtuoso.ops import escape_skill_string

    labels_by_segment: dict[tuple[int, int], list[dict[str, Any]]] = {}
    for label in routing.get("labels", []):
        labels_by_segment.setdefault((label["wire"], label["segment"]), []).append(label)
    commands = []
    for w, wire in enumerate(routing["wires"]):
        points = [_point(p, "wire point") for p in wire["points"]]
        for s, (a, b) in enumerate(zip(points, points[1:])):
            vertical = a[0] == b[0]
            label_calls = " ".join(
                f'schCreateWireLabel(cv rbWire list({float(l["xy"][0]):.6f} {float(l["xy"][1]):.6f}) '
                f'"{escape_skill_string(l["net"])}" "{_JUSTIFY}" "{"R90" if vertical else "R0"}" "stick" '
                f'{float(l.get("height", 0.0625)):.6f} nil)'
                for l in labels_by_segment.get((w, s), [])
            )
            commands.append(
                "let((rbWire) "
                f'rbWire = schCreateWire(cv "draw" "full" list(list({a[0]:.6f} {a[1]:.6f}) list({b[0]:.6f} {b[1]:.6f})) '
                f"{GRID} {GRID} 0.0) "
                "rbWire = if(listp(rbWire) car(rbWire) rbWire) "
                'unless(rbWire error("schCreateWire returned nil")) '
                f"{label_calls} t)"
            )
    return commands


def _atoms(a: tuple[float, float], b: tuple[float, float]) -> set[tuple[int, int, int, int]]:
    """Split an orthogonal segment into grid-step pieces, so merges and splits compare equal."""
    ax, ay, bx, by = (round(v / GRID) for v in (*a, *b))
    out = set()
    if ax == bx:
        for y in range(min(ay, by), max(ay, by)):
            out.add((ax, y, ax, y + 1))
    elif ay == by:
        for x in range(min(ax, bx), max(ax, bx)):
            out.add((x, ay, x + 1, ay))
    else:
        out.add((ax, ay, bx, by))  # non-orthogonal saved wire: compared as-is
    return out


def compare_explicit_geometry(routing: dict[str, Any], saved: dict[str, Any]) -> dict[str, Any]:
    """Saved OA wires must cover exactly the declared segments; labels must be saved on their nets."""
    expected: set = set()
    for wire in routing["wires"]:
        pts = [_point(p, "wire point") for p in wire["points"]]
        for a, b in zip(pts, pts[1:]):
            expected |= _atoms(a, b)
    observed: set = set()
    for wire in saved["wires"]:
        pts = [tuple(map(float, p)) for p in wire["points"]]
        for a, b in zip(pts, pts[1:]):
            observed |= _atoms(a, b)
    missing, extra = sorted(expected - observed), sorted(observed - expected)
    saved_labels = {(label["net"], label["text"]) for label in saved["labels"]}
    missing_labels = sorted({l["net"] for l in routing.get("labels", [])} - {net for net, _ in saved_labels})
    result = {
        "status": "passed" if not (missing or extra or missing_labels) else "failed",
        "expected_grid_steps": len(expected),
        "observed_grid_steps": len(observed),
        "missing_steps": [[s[0] * GRID, s[1] * GRID, s[2] * GRID, s[3] * GRID] for s in missing[:20]],
        "extra_steps": [[s[0] * GRID, s[1] * GRID, s[2] * GRID, s[3] * GRID] for s in extra[:20]],
        "missing_label_nets": missing_labels,
    }
    if result["status"] != "passed":
        raise ValueError(f"saved wires differ from explicit routing: {result}")
    return result
