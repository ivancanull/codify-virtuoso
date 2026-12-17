"""Layout tools for the F9 desk: an exact geometry report of an area ("look") and a few edit operations.

Virtuoso computes the geometry (ask_layout.il: Area Boolean Engine for merged metal and free space, the via
engine for vias); this module turns that into a short text a person or a model can act on, and plans edits
(grid-aligned tile-array fill, extend, chop, rectangle fill, edge stretch) as a list of operations that
ask_layout.il applies in one call. Nothing here names a layer, cell or rule: layers come from the technology
file, tile pitch and phase from the arrays already in the layout, and every threshold is an argument.

Coordinates are microns in the frame of the cellview being edited (the window's edit cellview).
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
from pathlib import Path
from typing import Any, Iterable, Sequence

from .ask import skill_string


SKILL_FILE = Path(__file__).with_name("ask_layout.il")
EPS = 1e-6

Box = tuple[float, float, float, float]  # x1, y1, x2, y2


# ---- boxes ---------------------------------------------------------------------------------------


def box(points: Sequence[Sequence[float]]) -> Box:
    xs = [float(p[0]) for p in points]
    ys = [float(p[1]) for p in points]
    return (min(xs), min(ys), max(xs), max(ys))


def width(b: Box) -> float:
    return b[2] - b[0]


def height(b: Box) -> float:
    return b[3] - b[1]


def overlaps(a: Box, b: Box) -> bool:
    """Positive-area overlap (touching edges do not count)."""
    return a[0] < b[2] - EPS and b[0] < a[2] - EPS and a[1] < b[3] - EPS and b[1] < a[3] - EPS


def contains(outer: Box, inner: Box) -> bool:
    return (inner[0] >= outer[0] - EPS and inner[1] >= outer[1] - EPS and
            inner[2] <= outer[2] + EPS and inner[3] <= outer[3] + EPS)


def holds(b: Box, x: float, y: float) -> bool:
    return b[0] - EPS <= x <= b[2] + EPS and b[1] - EPS <= y <= b[3] + EPS


def grow(b: Box, d: float) -> Box:
    return (b[0] - d, b[1] - d, b[2] + d, b[3] + d)


def snap(value: float, grid: float) -> float:
    return round(round(value / grid) * grid, 6) if grid > 0 else value


def fmt(v: float) -> str:
    text = f"{v:.3f}".rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def fmt_box(b: Box) -> str:
    return f"x {fmt(b[0])}..{fmt(b[2])}, y {fmt(b[1])}..{fmt(b[3])} ({fmt(width(b))} x {fmt(height(b))})"


def subtract(area: Box, holes: Iterable[Box]) -> list[Box]:
    """area minus holes, as a few non-overlapping rectangles (coordinate compression, then merge)."""
    holes = [h for h in holes if overlaps(h, area)]
    xs = sorted({area[0], area[2], *(min(max(v, area[0]), area[2]) for h in holes for v in (h[0], h[2]))})
    ys = sorted({area[1], area[3], *(min(max(v, area[1]), area[3]) for h in holes for v in (h[1], h[3]))})
    free = [[not any(overlaps((xs[i], ys[j], xs[i + 1], ys[j + 1]), h) for h in holes)
             for j in range(len(ys) - 1)] for i in range(len(xs) - 1)]
    cells = {(i, j) for i in range(len(xs) - 1) for j in range(len(ys) - 1) if free[i][j]}
    return [(xs[i1], ys[j1], xs[i2], ys[j2]) for i1, j1, i2, j2 in pack(cells)]


def pack(cells: set[tuple[int, int]]) -> list[tuple[int, int, int, int]]:
    """Cover a set of grid cells with few rectangles: runs along x, then stack equal runs along y.

    Returns (i1, j1, i2, j2) with i2 / j2 exclusive."""
    runs: dict[int, list[tuple[int, int]]] = {}
    for j in sorted({c[1] for c in cells}):
        row = sorted(i for i, jj in cells if jj == j)
        start = prev = None
        for i in row + [None]:
            if i is not None and prev is not None and i == prev + 1:
                prev = i
                continue
            if start is not None:
                runs.setdefault(j, []).append((start, prev + 1))
            start = prev = i
    out: list[tuple[int, int, int, int]] = []
    open_: dict[tuple[int, int], int] = {}
    for j in sorted(runs) + [None]:
        current = set(runs.get(j, [])) if j is not None else set()
        for run, j0 in list(open_.items()):
            if run not in current or j is None or j != last + 1:
                out.append((run[0], j0, run[1], last + 1))
                del open_[run]
        for run in current:
            open_.setdefault(run, j)
        last = j
    return sorted(out, key=lambda r: (r[1], r[0]))


# ---- the region readback -------------------------------------------------------------------------


@dataclass
class Layer:
    name: str
    metal: list[list[tuple[float, float]]]  # merged islands (outlines, tile holes filled)
    metal_tiles: list[Box]                  # the same metal as rectangles: obstacles for planning
    free_h: list[Box]                       # free space, maximal horizontal strips
    free_v: list[Box]                       # free space, maximal vertical strips
    holes_ignored: int


@dataclass
class Array:
    name: str
    master: str
    x: float
    y: float
    rows: int
    columns: int
    pitch_x: float
    pitch_y: float
    bbox: Box
    tile: Box           # tile bbox relative to the array origin (xy)
    tile_layers: list[str]
    orient: str = "R0"                        # orientation of the tiles in this frame
    origin_offset: tuple[float, float] = (0.0, 0.0)   # lower-left of the tile master's own bbox
    inside: str = ""                          # instance the array sits in ("" = top level)

    def origin_for(self, i: int, j: int) -> tuple[float, float]:
        """Where an unrotated copy of the tile must be placed so that it lands on cell (i, j)."""
        c = self.cell(i, j)
        return (c[0] - self.origin_offset[0], c[1] - self.origin_offset[1])

    def cell(self, i: int, j: int) -> Box:
        """Tile box of column i, row j (may be outside the current array)."""
        x = self.x + i * self.pitch_x
        y = self.y + j * self.pitch_y
        return (x + self.tile[0], y + self.tile[1], x + self.tile[2], y + self.tile[3])


@dataclass
class Region:
    cellview: str
    area: Box
    grid: float
    layers: dict[str, Layer]
    arrays: list[Array]
    instances: list[dict]
    shapes: list[dict]
    vias: list[dict]
    cell_bbox: Box | None = None

    @classmethod
    def from_json(cls, data: dict | str) -> "Region":
        d = json.loads(data) if isinstance(data, str) else data
        layers = {L["layer"]: Layer(L["layer"], [[tuple(p) for p in isl] for isl in L["metal"]],
                                    [box(t) for t in L["metal_tiles"]], [box(t) for t in L["free_h"]],
                                    [box(t) for t in L["free_v"]], int(L["holes_ignored"]))
                  for L in d["layers"]}
        arrays = [Array(a["name"], a["master"], a["xy"][0], a["xy"][1], int(a["rows"]), int(a["columns"]),
                        a["pitch"][0], a["pitch"][1], box(a["bbox"]), box(a["tile_bbox"]), list(a["tile_layers"]),
                        a.get("orient", "R0"), tuple(a.get("origin_offset", a["tile_bbox"][0])), a.get("inside", ""))
                  for a in d["arrays"]]
        return cls(d["cellview"], box(d["box"]), float(d["grid"]), layers, arrays, d["instances"],
                   d["shapes"], d["vias"], box(d["cell_bbox"]) if d.get("cell_bbox") else None)

    def array(self, name: str) -> Array:
        for a in self.arrays:
            if a.name == name:
                return a
        raise ValueError(f"no array named {name!r} in the area (arrays: {[a.name for a in self.arrays]})")


# ---- the "look" report ---------------------------------------------------------------------------


def jogs(outline: Sequence[tuple[float, float]], area: Box, limit: float) -> list[tuple[float, float, float]]:
    """Short edges (0 < length < limit) of a merged outline, not on the area border: steps between
    shapes that almost line up. Returns (x, y, length) at each edge's midpoint."""
    out = []
    points = list(outline)
    for (x1, y1), (x2, y2) in zip(points, points[1:] + points[:1]):
        length = math.hypot(x2 - x1, y2 - y1)
        on_border = ((abs(x1 - x2) < EPS and (abs(x1 - area[0]) < EPS or abs(x1 - area[2]) < EPS)) or
                     (abs(y1 - y2) < EPS and (abs(y1 - area[1]) < EPS or abs(y1 - area[3]) < EPS)))
        if EPS < length < limit and not on_border:
            out.append(((x1 + x2) / 2, (y1 + y2) / 2, length))
    return out


def phase_groups(arrays: Sequence[Array], grid: float) -> list[str]:
    """Arrays with the same pitch (any tile) whose grids are offset from each other."""
    lines = []
    groups: dict[tuple, list[Array]] = {}
    for a in arrays:
        groups.setdefault((round(a.pitch_x, 6), round(a.pitch_y, 6)), []).append(a)
    for (px, py), members in groups.items():
        if len(members) < 2:
            continue
        ref = max(members, key=lambda a: a.rows * a.columns)
        for a in members:
            if a is ref:
                continue
            dx = (a.x - ref.x) % px
            dy = (a.y - ref.y) % py
            dx = dx - px if dx > px / 2 else dx
            dy = dy - py if dy > py / 2 else dy
            if abs(dx) > grid / 2 or abs(dy) > grid / 2:
                lines.append(f"{a.name} is off {ref.name}'s grid by dx {fmt(dx)}, dy {fmt(dy)}")
    return lines


def _bounded_sliver(t: Box, area: Box, limit: float) -> bool:
    """A free strip narrower than limit whose narrow sides are metal, not the area border."""
    narrow_x = width(t) < limit - EPS and t[0] > area[0] + EPS and t[2] < area[2] - EPS
    narrow_y = height(t) < limit - EPS and t[1] > area[1] + EPS and t[3] < area[3] - EPS
    return narrow_x or narrow_y


def under_cursor(region: Region, x: float, y: float) -> list[str]:
    """Arrays (with the tile's column and row) and instances at the point."""
    out = []
    for a in region.arrays:
        if holds(a.bbox, x, y):
            i = int((x - a.x) // a.pitch_x)
            j = int((y - a.y) // a.pitch_y)
            out.append(f"array {a.name} (column {i + 1} of {a.columns}, row {j + 1} of {a.rows})")
    for inst in region.instances:
        if holds(box(inst["bbox"]), x, y):
            out.append(f"instance {inst['name']} ({inst['master'].split('/', 1)[-1]})")
    return out


def look_text(region: Region, cursor: tuple[float, float] | None = None, *, sliver: float | None = None,
              jog: float = 0.5, shown: int = 6) -> str:
    """A short report of an area: arrays and their grids, instances, and per metal layer what is at the
    cursor, the free strips through it, enclosed gaps, slivers and jogs."""
    pitches = [min(a.pitch_x, a.pitch_y) for a in region.arrays]
    sliver = sliver if sliver is not None else (min(pitches) if pitches else 1.0)
    lines = [f"Area {fmt_box(region.area)} in {region.cellview}"
             + (f", cursor ({fmt(cursor[0])}, {fmt(cursor[1])})" if cursor else "") + "."]
    for a in sorted(region.arrays, key=lambda a: a.name)[:3 * shown]:
        lines.append(f"  array {a.name}{' (' + a.orient + ')' if a.orient != 'R0' else ''}: {a.columns} x {a.rows} of {a.master.split('/', 1)[-1]}, pitch "
                     f"{fmt(a.pitch_x)} x {fmt(a.pitch_y)}, {fmt_box(a.bbox)}, layers {', '.join(a.tile_layers)}")
    lines += [f"  grid: {line}" for line in phase_groups(region.arrays, region.grid)]
    if cursor:
        here = under_cursor(region, *cursor)
        lines.append("  at the cursor: " + ("; ".join(here) if here else "no array or instance"))
    for inst in region.instances[:shown]:
        lines.append(f"  instance {inst['name']} ({inst['master'].split('/', 1)[-1]}), {fmt_box(box(inst['bbox']))}")
    if len(region.instances) > shown:
        lines.append(f"  (+{len(region.instances) - shown} more instances)")
    for layer in region.layers.values():
        lines.append(f"{layer.name}:")
        if cursor:
            x, y = cursor
            if any(holds(t, x, y) for t in layer.metal_tiles):
                lines.append("  cursor is on metal")
            else:
                h = next((t for t in layer.free_h if holds(t, x, y)), None)
                v = next((t for t in layer.free_v if holds(t, x, y)), None)
                if h:
                    lines.append(f"  free strip through the cursor, horizontal: {fmt_box(h)}")
                if v:
                    lines.append(f"  free strip through the cursor, vertical: {fmt_box(v)}")
        free = layer.free_h
        gaps = [t for t in free if contains(grow(region.area, -EPS), t) and t[0] > region.area[0] + EPS
                and t[1] > region.area[1] + EPS and t[2] < region.area[2] - EPS and t[3] < region.area[3] - EPS]
        slivers = [t for t in free if t not in gaps and _bounded_sliver(t, region.area, sliver)]
        if cursor:
            gaps.sort(key=lambda t: math.dist(cursor, ((t[0] + t[2]) / 2, (t[1] + t[3]) / 2)))
            slivers.sort(key=lambda t: math.dist(cursor, ((t[0] + t[2]) / 2, (t[1] + t[3]) / 2)))
        for t in gaps[:shown]:
            lines.append(f"  enclosed gap: {fmt_box(t)}")
        for t in slivers[:shown]:
            lines.append(f"  sliver (narrower than {fmt(sliver)}): {fmt_box(t)}")
        steps = [j for outline in layer.metal for j in jogs(outline, region.area, jog)]
        if cursor:
            steps.sort(key=lambda j: math.dist(cursor, j[:2]))
        for x, y, length in steps[:shown]:
            lines.append(f"  jog {fmt(length)} at ({fmt(x)}, {fmt(y)})")
        if layer.holes_ignored:
            lines.append(f"  ({layer.holes_ignored} holes inside tiles ignored)")
    return "\n".join(lines)


# ---- planning edits ------------------------------------------------------------------------------


def obstacles(region: Region, layers: Iterable[str], clearance: float, exclude: Iterable[Box] = ()) -> list[Box]:
    exclude = list(exclude)
    out = []
    for name in layers:
        if name in region.layers:
            for t in region.layers[name].metal_tiles:
                if not any(contains(e, t) for e in exclude):
                    out.append(grow(t, clearance))
    return out


def grid_cells(ref: Array, area: Box) -> tuple[range, range]:
    """Column and row indices (relative to ref's origin) of tiles that fit inside area."""
    i1 = math.ceil((area[0] - ref.x - ref.tile[0]) / ref.pitch_x - EPS)
    i2 = math.floor((area[2] - ref.x - ref.tile[2]) / ref.pitch_x + EPS)
    j1 = math.ceil((area[1] - ref.y - ref.tile[1]) / ref.pitch_y - EPS)
    j2 = math.floor((area[3] - ref.y - ref.tile[3]) / ref.pitch_y + EPS)
    return range(i1, i2 + 1), range(j1, j2 + 1)


def allowed_cells(region: Region, ref: Array, area: Box, clearance: float = 0.0,
                  avoid: Iterable[str] = ()) -> set[tuple[int, int]]:
    """Grid positions of ref's tile inside area that overlap no metal on the tile's layers (or on avoid)."""
    blocked = obstacles(region, [*ref.tile_layers, *avoid], clearance)
    cols, rows = grid_cells(ref, area)
    out = set()
    for i in cols:
        for j in rows:
            cell = ref.cell(i, j)
            if not any(overlaps(cell, b) for b in blocked):
                out.add((i, j))
    return out


def plan_fill_array(region: Region, like: str, area: Box, *, clearance: float = 0.0, avoid: Iterable[str] = (),
                    name: str | None = None, remainder: bool = False) -> list[list]:
    """Fill the free part of area with tile arrays on the grid of array `like` (same tile, pitch and
    phase), as few rectangular arrays as possible. remainder: also fill what is left (narrower than a
    tile) with plain rectangles on the tile's layers."""
    ref = region.array(like)
    if ref.orient not in ("R0",) and abs(width(ref.tile) - height(ref.tile)) > EPS:
        raise ValueError(f"{like} has rotated, non-square tiles ({ref.orient}); use a top-level array as the reference")
    lib, cell, view = ref.master.split("/")
    cells = allowed_cells(region, ref, area, clearance, avoid)
    ops: list[list] = []
    base = name or f"{like}_F"
    taken = {a.name for a in region.arrays} | {i["name"] for i in region.instances}
    placed: list[Box] = []
    for k, (i1, j1, i2, j2) in enumerate(pack(cells)):
        new = base if k == 0 and base not in taken else f"{base}{k}"
        while new in taken:
            new += "x"
        taken.add(new)
        ox, oy = ref.origin_for(i1, j1)
        x, y = snap(ox, region.grid), snap(oy, region.grid)
        ops.append(["array", new, lib, cell, view, [x, y], j2 - j1, i2 - i1, [ref.pitch_x, ref.pitch_y]])
        first, last = ref.cell(i1, j1), ref.cell(i2 - 1, j2 - 1)
        placed.append((first[0], first[1], last[2], last[3]))
    if remainder:
        for layer in ref.tile_layers:
            blocked = obstacles(region, [layer, *avoid], clearance) + placed
            for r in subtract(area, blocked):
                r = tuple(snap(v, region.grid) for v in r)
                if width(r) > EPS and height(r) > EPS:
                    ops.append(["rect", layer, "drawing", [[r[0], r[1]], [r[2], r[3]]]])
    return ops


def plan_fill_rect(region: Region, layer: str, area: Box, *, clearance: float = 0.0, purpose: str = "drawing",
                   min_size: float = 0.0) -> list[list]:
    """Fill the free part of area on one layer with plain rectangles (few, non-overlapping)."""
    ops = []
    for r in subtract(area, obstacles(region, [layer], clearance)):
        r = tuple(snap(v, region.grid) for v in r)
        if min(width(r), height(r)) > max(min_size, EPS):
            ops.append(["rect", layer, purpose, [[r[0], r[1]], [r[2], r[3]]]])
    return ops


SIDES = ("left", "right", "bottom", "top")


def plan_extend_array(region: Region, name: str, side: str, *, until: float | None = None,
                      clearance: float = 0.0, avoid: Iterable[str] = (), max_steps: int = 100000) -> list[list]:
    """Grow an array on one side, one row or column at a time, while the new tiles are free (and, with
    until, not past that coordinate). Returns one setArray operation, or nothing if it cannot grow."""
    if side not in SIDES:
        raise ValueError(f"side must be one of {SIDES}")
    a = region.array(name)
    if a.inside:
        raise ValueError(f"{name} is inside instance {a.inside}; edit that cell, or fill next to it with --like")
    own = (a.bbox,)
    blocked = obstacles(region, [*a.tile_layers, *avoid], clearance, exclude=own)
    i1, i2, j1, j2 = 0, a.columns - 1, 0, a.rows - 1
    bound = region.area
    if region.cell_bbox:   # never grow past the cell's own outline (nothing blocks it out there)
        c = region.cell_bbox
        bound = (max(bound[0], c[0]), max(bound[1], c[1]), min(bound[2], c[2]), min(bound[3], c[3]))
    steps = 0
    while steps < max_steps:
        if side == "right":
            line = [a.cell(i2 + 1, j) for j in range(j1, j2 + 1)]
            limit_ok = until is None or line[0][2] <= until + EPS
        elif side == "left":
            line = [a.cell(i1 - 1, j) for j in range(j1, j2 + 1)]
            limit_ok = until is None or line[0][0] >= until - EPS
        elif side == "top":
            line = [a.cell(i, j2 + 1) for i in range(i1, i2 + 1)]
            limit_ok = until is None or line[0][3] <= until + EPS
        else:
            line = [a.cell(i, j1 - 1) for i in range(i1, i2 + 1)]
            limit_ok = until is None or line[0][1] >= until - EPS
        inside = all(contains(bound, c) for c in line)
        if not (limit_ok and inside) or any(overlaps(c, b) for c in line for b in blocked):
            break
        if side == "right":
            i2 += 1
        elif side == "left":
            i1 -= 1
        elif side == "top":
            j2 += 1
        else:
            j1 -= 1
        steps += 1
    if steps == 0:
        return []
    x = snap(a.x + i1 * a.pitch_x, region.grid)
    y = snap(a.y + j1 * a.pitch_y, region.grid)
    return [["setArray", name, j2 - j1 + 1, i2 - i1 + 1, [x, y]]]


def plan_chop_array(region: Region, name: str, area: Box) -> list[list]:
    """Remove the tiles of an array that overlap area; what remains becomes a few rectangular arrays
    (the first keeps the name)."""
    a = region.array(name)
    if a.inside:
        raise ValueError(f"{name} is inside instance {a.inside}; edit that cell instead")
    keep = {(i, j) for i in range(a.columns) for j in range(a.rows) if not overlaps(a.cell(i, j), area)}
    if len(keep) == a.columns * a.rows:
        return []
    lib, cell, view = a.master.split("/")
    parts = pack(keep)
    ops: list[list] = []
    taken = {b.name for b in region.arrays} | {i["name"] for i in region.instances}
    if not parts:
        return [["deleteInst", name]]
    for k, (i1, j1, i2, j2) in enumerate(parts):
        x = snap(a.x + i1 * a.pitch_x, region.grid)
        y = snap(a.y + j1 * a.pitch_y, region.grid)
        if k == 0:
            ops.append(["setArray", name, j2 - j1, i2 - i1, [x, y]])
            continue
        new = f"{name}_{k}"
        while new in taken:
            new += "x"
        taken.add(new)
        ops.append(["array", new, lib, cell, view, [x, y], j2 - j1, i2 - i1, [a.pitch_x, a.pitch_y]])
    return ops


def plan_stretch_rect(layer: str, purpose: str, old: Box, side: str, to: float, grid: float) -> list[list]:
    """Move one edge of a top-level rectangle to a coordinate (flush with another edge)."""
    if side not in SIDES:
        raise ValueError(f"side must be one of {SIDES}")
    new = list(old)
    new[{"left": 0, "bottom": 1, "right": 2, "top": 3}[side]] = snap(to, grid)
    if new[2] - new[0] <= EPS or new[3] - new[1] <= EPS:
        raise ValueError(f"stretching the {side} edge to {to} leaves no rectangle")
    return [["setRect", layer, purpose, [[old[0], old[1]], [old[2], old[3]]], [[new[0], new[1]], [new[2], new[3]]]]]


# ---- SKILL ---------------------------------------------------------------------------------------


def skill_value(value: Any) -> str:
    if isinstance(value, bool):
        return "t" if value else "nil"
    if isinstance(value, str):
        return skill_string(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return f"{value:.6f}".rstrip("0").rstrip(".") if value != int(value) else f"{value:.1f}"
    if isinstance(value, (list, tuple)):
        return "list(" + " ".join(skill_value(v) for v in value) + ")"
    if value is None:
        return "nil"
    raise TypeError(f"no SKILL form for {value!r}")


def target_value(target: int | str) -> str:
    """A window number, or "LIB/CELL/VIEW"."""
    return str(int(target)) if isinstance(target, int) or str(target).isdigit() else skill_string(str(target))


def _load(prefix_files: Sequence[Path]) -> str:
    return " ".join(f"load({skill_string(str(p))})" for p in prefix_files)


def region_skill(target: int | str, area: Box, layers: Sequence[str] | None = None,
                 hole_max: float | None = None) -> str:
    from .ask import SKILL_FILE as ASK_FILE
    args = [target_value(target), skill_value([[area[0], area[1]], [area[2], area[3]]]),
            skill_value(list(layers)) if layers else "nil"]
    if hole_max is not None:
        args.append(skill_value(float(hole_max)))
    return (f"progn(unless(fboundp('askClaudeJsonObject) {_load([ASK_FILE])}) {_load([SKILL_FILE])} "
            f"askLayoutRegion({' '.join(args)}))")


def apply_skill(target: int | str, ops: Sequence[Sequence]) -> str:
    from .ask import SKILL_FILE as ASK_FILE
    return (f"progn(unless(fboundp('askClaudeJsonObject) {_load([ASK_FILE])}) {_load([SKILL_FILE])} "
            f"askLayoutApply({target_value(target)} {skill_value([list(op) for op in ops])}))")


def preview_items(ops: Sequence[Sequence], region: Region | None = None) -> list[dict]:
    """Highlight boxes for planned operations (for `codify ask highlight` / askClaudeShow)."""
    items = []
    for op in ops:
        kind = op[0]
        if kind == "rect":
            items.append({"severity": "ok", "kind": "box", "coords": op[3], "label": f"{op[1]}"})
        elif kind == "array":
            x, y = op[5]
            rows, cols = op[6], op[7]
            px, py = op[8]
            items.append({"severity": "ok", "kind": "box",
                          "coords": [[x, y], [x + cols * px, y + rows * py]], "label": f"{op[1]} {cols}x{rows}"})
        elif kind == "setArray":
            x, y = op[4]
            a = region.array(op[1]) if region else None
            px, py = (a.pitch_x, a.pitch_y) if a else (0, 0)
            items.append({"severity": "info", "kind": "box",
                          "coords": [[x, y], [x + op[3] * px, y + op[2] * py]], "label": f"{op[1]} {op[3]}x{op[2]}"})
        elif kind == "setRect":
            items.append({"severity": "info", "kind": "box", "coords": op[4], "label": op[1]})
        elif kind in ("chop", "vias"):
            items.append({"severity": "warn" if kind == "chop" else "ok", "kind": "box",
                          "coords": op[3] if kind == "chop" else op[1], "label": kind})
        elif kind in ("deleteInst", "deleteRect"):
            items.append({"severity": "error", "kind": "box",
                          "coords": op[3] if kind == "deleteRect" else
                          [list(region.array(op[1]).bbox[:2]), list(region.array(op[1]).bbox[2:])] if region else [[0, 0], [0, 0]],
                          "label": "delete"})
    return items


def apply_text(result: dict, shown: int = 6) -> str:
    """What was created, changed or removed; many vias of one kind are summed up in one line."""
    lines = [f"{result['cellview']}: {result['status']}"
             + (", unsaved edits" if result.get("unsaved_edits") else "")]
    for r in result["results"]:
        if "error" in r:
            lines.append(f"  {r['op']}: ERROR {r['error']}")
            continue
        for what in ("created", "changed", "deleted"):
            figs = r.get(what, [])
            vias = [f for f in figs if "via" in f]
            if len(vias) > shown:
                kinds: dict[str, list] = {}
                for f in vias:
                    kinds.setdefault(f["via"], []).append(f)
                for name, group in kinds.items():
                    cuts = sum(int(f["cuts"][0]) * int(f["cuts"][1]) for f in group)
                    lines.append(f"  {r['op']}: {what} {len(group)} vias {name}, {cuts} cuts, "
                                 f"within {fmt_box(box([p for f in group for p in f['bbox']]))}")
                figs = [f for f in figs if "via" not in f]
            if not figs and not vias and r["op"] == "vias" and what == "created":
                lines.append("  vias: none placed (no overlap large enough for a cut, or vias already there)")
            for fig in figs:
                lines.append(f"  {r['op']}: {what} {describe(fig)}")
    return "\n".join(lines)


def describe(fig: dict) -> str:
    if "rows" in fig:
        return (f"array {fig['name']} {fig['columns']} x {fig['rows']} at ({fmt(fig['xy'][0])}, {fmt(fig['xy'][1])}), "
                f"{fmt_box(box(fig['bbox']))}")
    if "via" in fig:
        cuts = fig.get("cuts", [1, 1])
        return f"via {fig['via']} {int(cuts[0])} x {int(cuts[1])} cuts, {fmt_box(box(fig['bbox']))}"
    if "master" in fig:
        return f"instance {fig.get('name')} ({fig['master']}), {fmt_box(box(fig['bbox']))}"
    where = fmt_box(box(fig["bbox"])) if fig.get("bbox") else ""
    return f"{fig.get('type')} {fig.get('layer', '')}/{fig.get('purpose', '')} {where}".strip()
