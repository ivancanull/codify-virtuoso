"""Terminal-aware labeled-stub builders for arbitrary schematic symbols."""

from __future__ import annotations

from typing import Any, Literal

from .device_reader import require_identifier


Direction = Literal["auto", "up", "down", "left", "right"]
CardinalDirection = Literal["up", "down", "left", "right"]

_DIRECTIONS = frozenset(("auto", "up", "down", "left", "right"))
_CARDINAL_DIRECTIONS = frozenset(("up", "down", "left", "right"))
_OFFSETS: dict[CardinalDirection, tuple[float, float]] = {
    "left": (-1.0, 0.0), "right": (1.0, 0.0), "down": (0.0, -1.0), "up": (0.0, 1.0),
}


def _require_direction(direction: str, *, allow_auto: bool) -> None:
    allowed = _DIRECTIONS if allow_auto else _CARDINAL_DIRECTIONS
    if direction not in allowed:
        raise ValueError(f"direction must be one of {sorted(allowed)}, got {direction!r}")


def _endpoint_expr(point: str, direction: str, length: float) -> str:
    """Return SKILL that extends a point in one explicit cardinal direction."""
    return (
        "cond("
        f'({direction} == "right" list(xCoord({point}) + {length:g} yCoord({point}))) '
        f'({direction} == "left" list(xCoord({point}) - {length:g} yCoord({point}))) '
        f'({direction} == "up" list(xCoord({point}) yCoord({point}) + {length:g})) '
        f'({direction} == "down" list(xCoord({point}) yCoord({point}) - {length:g})) '
        "(t nil))"
    )


def schematic_label_instance_term(
    instance_name: str,
    term_name: str,
    net_name: str,
    *,
    cv_expr: str = "cv",
    direction: Direction = "auto",
    extension_length: float = 0.5,
    branch_direction: CardinalDirection | None = None,
    branch_length: float = 0.25,
    justification: str = "lowerCenter",
    rotation: str = "auto",
    style: str = "stick",
    height: float = 0.0625,
) -> str:
    """Build a labeled, electrically bound terminal stub for any symbol.

    ``direction="auto"`` selects the nearest edge of the transformed symbol
    bounding box to the terminal figure.  The stub therefore points away from
    the symbol regardless of terminal spelling, device family, or instance
    orientation.  A caller can override that direction when manual layout is
    required.  An optional branch moves any label without making a second net
    label at the terminal.

    Explicit directions are in world coordinates.  ``rotation="auto"``
    aligns the label with the final wire segment, including a branch.
    """
    from virtuoso_bridge.virtuoso.ops import escape_skill_string

    _require_direction(direction, allow_auto=True)
    if branch_direction is not None:
        _require_direction(branch_direction, allow_auto=False)
    if extension_length <= 0:
        raise ValueError("extension_length must be positive")
    if branch_length <= 0:
        raise ValueError("branch_length must be positive")
    if height <= 0:
        raise ValueError("height must be positive")

    escaped_instance = escape_skill_string(instance_name)
    escaped_term = escape_skill_string(term_name)
    escaped_net = escape_skill_string(net_name)
    escaped_justification = escape_skill_string(justification)
    escaped_style = escape_skill_string(style)

    direction_expr = "rbAutoDirection" if direction == "auto" else f'"{direction}"'
    final_direction_expr = f'"{branch_direction}"' if branch_direction else "rbDirection"
    rotation_expr = (
        f'if(member(rbFinalDirection list("left" "right")) "R0" "R90")'
        if rotation == "auto"
        else f'"{escape_skill_string(rotation)}"'
    )
    branch_setup = (
        f"rbBranchEnd = {_endpoint_expr('rbStubEnd', f'\"{branch_direction}\"', branch_length)} "
        "rbLabelWire = when(rbStubEnd && rbBranchEnd "
        f'schCreateWire({cv_expr} "route" "full" list(rbStubEnd rbBranchEnd) 0 0 0 nil nil)) '
        "rbLabelWireObj = if(listp(rbLabelWire) car(rbLabelWire) rbLabelWire) "
        "rbLabelStart = rbStubEnd rbLabelEnd = rbBranchEnd "
        if branch_direction
        else "rbLabelWire = rbMainWire rbLabelWireObj = rbMainWireObj rbLabelStart = rbCtr rbLabelEnd = rbStubEnd "
    )

    return (
        "let((rbInst rbTerm rbPin rbFig rbLocalBBox rbLocalCtr rbCtr rbMasterBBox "
        "rbLeft rbRight rbBottom rbTop rbAutoDirection rbDirection rbStubEnd rbMainWire rbMainWireObj rbBranchEnd "
        "rbLabelWire rbLabelWireObj rbLabelStart rbLabelEnd rbLabelPoint rbFinalDirection) "
        f'rbInst = car(setof(x {cv_expr}~>instances x~>name == "{escaped_instance}")) '
        'unless(rbInst error("instance not found")) '
        f'rbTerm = car(setof(x rbInst~>master~>terminals x~>name == "{escaped_term}")) '
        'unless(rbTerm error("terminal not found")) '
        "rbPin = when(rbTerm car(rbTerm~>pins)) rbFig = when(rbPin car(rbPin~>figs)) "
        "rbLocalBBox = when(rbFig rbFig~>bBox) "
        "rbLocalCtr = when(rbLocalBBox list((xCoord(car(rbLocalBBox)) + xCoord(cadr(rbLocalBBox))) / 2.0 "
        "(yCoord(car(rbLocalBBox)) + yCoord(cadr(rbLocalBBox))) / 2.0)) "
        "rbCtr = when(rbLocalCtr dbTransformPoint(rbLocalCtr rbInst~>transform)) "
        "rbMasterBBox = when(rbInst dbTransformBBox(rbInst~>master~>bBox rbInst~>transform)) "
        "rbLeft = when(rbCtr && rbMasterBBox xCoord(rbCtr) - xCoord(car(rbMasterBBox))) "
        "rbRight = when(rbCtr && rbMasterBBox xCoord(cadr(rbMasterBBox)) - xCoord(rbCtr)) "
        "rbBottom = when(rbCtr && rbMasterBBox yCoord(rbCtr) - yCoord(car(rbMasterBBox))) "
        "rbTop = when(rbCtr && rbMasterBBox yCoord(cadr(rbMasterBBox)) - yCoord(rbCtr)) "
        "rbAutoDirection = when(rbLeft && rbRight && rbBottom && rbTop cond("
        '(rbLeft <= rbRight && rbLeft <= rbBottom && rbLeft <= rbTop "left") '
        '(rbRight <= rbBottom && rbRight <= rbTop "right") '
        '(rbBottom <= rbTop "down") '
        '(t "up"))) '
        f"rbDirection = {direction_expr} "
        f"rbStubEnd = when(rbCtr && rbDirection {_endpoint_expr('rbCtr', 'rbDirection', extension_length)}) "
        "rbMainWire = when(rbCtr && rbStubEnd "
        f'schCreateWire({cv_expr} "route" "full" list(rbCtr rbStubEnd) 0 0 0 nil nil)) '
        "rbMainWireObj = if(listp(rbMainWire) car(rbMainWire) rbMainWire) "
        f"{branch_setup}"
        f"rbFinalDirection = {final_direction_expr} "
        "rbLabelPoint = when(rbLabelStart && rbLabelEnd list("
        "(xCoord(rbLabelStart) + xCoord(rbLabelEnd)) / 2.0 "
        "(yCoord(rbLabelStart) + yCoord(rbLabelEnd)) / 2.0)) "
        "when(rbLabelWireObj && rbLabelPoint "
        f'schCreateWireLabel({cv_expr} rbLabelWireObj rbLabelPoint "{escaped_net}" '
        f'"{escaped_justification}" {rotation_expr} "{escaped_style}" {height:g} nil)))'
    )


def terminal_direction_read_skill(library: str, cell: str, view: str = "schematic") -> str:
    """Read the same auto-direction geometry used by the stub builder."""
    library = require_identifier(library, "library")
    cell = require_identifier(cell, "cell")
    return f'''let((cv out rbPin rbFig rbLocalBBox rbLocalCtr rbCtr rbMasterBBox rbLeft rbRight rbBottom rbTop rbDirection)
  cv = dbOpenCellViewByType("{library}" "{cell}" "{view}" "schematic" "r")
  unless(cv error("cannot open saved schematic for terminal-direction readback"))
  out = nil
  foreach(rbInst cv~>instances
    foreach(rbTerm rbInst~>master~>terminals
      rbPin = when(rbTerm car(rbTerm~>pins))
      rbFig = when(rbPin car(rbPin~>figs))
      rbLocalBBox = when(rbFig rbFig~>bBox)
      rbLocalCtr = when(rbLocalBBox list((xCoord(car(rbLocalBBox)) + xCoord(cadr(rbLocalBBox))) / 2.0 (yCoord(car(rbLocalBBox)) + yCoord(cadr(rbLocalBBox))) / 2.0))
      rbCtr = when(rbLocalCtr dbTransformPoint(rbLocalCtr rbInst~>transform))
      rbMasterBBox = when(rbInst dbTransformBBox(rbInst~>master~>bBox rbInst~>transform))
      rbLeft = when(rbCtr && rbMasterBBox xCoord(rbCtr) - xCoord(car(rbMasterBBox)))
      rbRight = when(rbCtr && rbMasterBBox xCoord(cadr(rbMasterBBox)) - xCoord(rbCtr))
      rbBottom = when(rbCtr && rbMasterBBox yCoord(rbCtr) - yCoord(car(rbMasterBBox)))
      rbTop = when(rbCtr && rbMasterBBox yCoord(cadr(rbMasterBBox)) - yCoord(rbCtr))
      rbDirection = when(rbLeft && rbRight && rbBottom && rbTop cond(
        (rbLeft <= rbRight && rbLeft <= rbBottom && rbLeft <= rbTop "left")
        (rbRight <= rbBottom && rbRight <= rbTop "right")
        (rbBottom <= rbTop "down")
        (t "up")))
      out = cons(list(rbInst~>name rbTerm~>name rbCtr rbMasterBBox rbLeft rbRight rbBottom rbTop rbDirection) out)))
  dbClose(cv)
  reverse(out))'''


def parse_terminal_direction_output(raw: str) -> list[dict[str, Any]]:
    """Parse terminal geometry records without discarding ties or distances."""
    from virtuoso_bridge.virtuoso.skill_output import parse_sexpr

    parsed = parse_sexpr(raw)
    if not isinstance(parsed, list):
        raise ValueError("terminal-direction response must be a list")
    fields = ("instance", "terminal", "point", "symbol_bbox", "left", "right", "bottom", "top", "direction")
    records: list[dict[str, Any]] = []
    for row in parsed:
        if not isinstance(row, list) or len(row) != len(fields):
            raise ValueError("terminal-direction response row has unexpected shape")
        records.append(dict(zip(fields, row)))
    return records


def read_terminal_directions(client: Any, library: str, cell: str, view: str = "schematic") -> list[dict[str, Any]]:
    """Read all terminal auto-direction decisions for an explicit schematic."""
    result = client.execute_skill(terminal_direction_read_skill(library, cell, view), timeout=30)
    if result.errors:
        raise RuntimeError(f"terminal-direction readback failed: {result.errors}")
    return parse_terminal_direction_output(str(result.output or ""))


def terminal_position_read_skill(library: str, cell: str, view: str = "schematic") -> str:
    """Read transformed terminal anchors without choosing a label direction."""
    library = require_identifier(library, "library")
    cell = require_identifier(cell, "cell")
    return f'''let((cv out rbPin rbFig rbLocalBBox rbLocalCtr rbCtr)
  cv = dbOpenCellViewByType("{library}" "{cell}" "{view}" "schematic" "r")
  unless(cv error("cannot open saved schematic for terminal-position readback"))
  out = nil
  foreach(rbInst cv~>instances
    foreach(rbTerm rbInst~>master~>terminals
      rbPin = when(rbTerm car(rbTerm~>pins))
      rbFig = when(rbPin car(rbPin~>figs))
      rbLocalBBox = when(rbFig rbFig~>bBox)
      rbLocalCtr = when(rbLocalBBox list((xCoord(car(rbLocalBBox)) + xCoord(cadr(rbLocalBBox))) / 2.0 (yCoord(car(rbLocalBBox)) + yCoord(cadr(rbLocalBBox))) / 2.0))
      rbCtr = when(rbLocalCtr dbTransformPoint(rbLocalCtr rbInst~>transform))
      out = cons(list(rbInst~>name rbTerm~>name rbCtr) out)))
  dbClose(cv)
  reverse(out))'''


def parse_terminal_position_output(raw: str) -> list[dict[str, Any]]:
    """Parse terminal anchors used by the pin-cloud expansion planner."""
    from virtuoso_bridge.virtuoso.skill_output import parse_sexpr

    parsed = parse_sexpr(raw)
    if not isinstance(parsed, list):
        raise ValueError("terminal-position response must be a list")
    records: list[dict[str, Any]] = []
    for row in parsed:
        if not isinstance(row, list) or len(row) != 3:
            raise ValueError("terminal-position response row has unexpected shape")
        instance, terminal, point = row
        records.append({"instance": instance, "terminal": terminal, "point": point})
    return records


def read_terminal_positions(client: Any, library: str, cell: str, view: str = "schematic") -> list[dict[str, Any]]:
    """Read terminal anchors; direction is derived only by the common planner."""
    result = client.execute_skill(terminal_position_read_skill(library, cell, view), timeout=30)
    if result.errors:
        raise RuntimeError(f"terminal-position readback failed: {result.errors}")
    return parse_terminal_position_output(str(result.output or ""))


def _candidate_directions(points: dict[str, tuple[float, float]]) -> dict[str, tuple[CardinalDirection, ...]]:
    """Expand the pin-cloud bounding box into cardinal outward candidates."""
    if len(points) == 1:
        # A one-pin global symbol has no cloud geometry; use a stable stub side.
        return {next(iter(points)): ("down",)}
    if len(points) == 2:
        (first_name, first), (second_name, second) = sorted(points.items())
        dx, dy = second[0] - first[0], second[1] - first[1]
        if dx == 0.0 and dy == 0.0:
            raise ValueError("two-terminal pin cloud has coincident pin centers")
        if abs(dx) >= abs(dy):
            return {first_name: (("right" if dx < 0 else "left"),), second_name: (("left" if dx < 0 else "right"),)}
        return {first_name: (("up" if dy < 0 else "down"),), second_name: (("down" if dy < 0 else "up"),)}
    xs = [point[0] for point in points.values()]
    ys = [point[1] for point in points.values()]
    left, right, bottom, top = min(xs), max(xs), min(ys), max(ys)
    candidates: dict[str, tuple[CardinalDirection, ...]] = {}
    for name, (x, y) in points.items():
        distances: dict[CardinalDirection, float] = {
            "left": x - left, "right": right - x, "down": y - bottom, "up": top - y,
        }
        minimum = min(distances.values())
        candidates[name] = tuple(direction for direction, distance in distances.items() if distance == minimum)
    return candidates


def _segments_intersect(
    first: tuple[float, float, float, float], second: tuple[float, float, float, float]
) -> bool:
    """Return whether two closed axis-aligned terminal stubs touch or cross."""
    ax0, ay0, ax1, ay1 = first
    bx0, by0, bx1, by1 = second
    first_horizontal = ay0 == ay1
    second_horizontal = by0 == by1
    if first_horizontal and second_horizontal:
        return ay0 == by0 and max(min(ax0, ax1), min(bx0, bx1)) <= min(max(ax0, ax1), max(bx0, bx1))
    if not first_horizontal and not second_horizontal:
        return ax0 == bx0 and max(min(ay0, ay1), min(by0, by1)) <= min(max(ay0, ay1), max(by0, by1))
    horizontal, vertical = (first, second) if first_horizontal else (second, first)
    hx0, hy, hx1, _ = horizontal
    vx, vy0, _, vy1 = vertical
    return min(hx0, hx1) <= vx <= max(hx0, hx1) and min(vy0, vy1) <= hy <= max(vy0, vy1)


def plan_terminal_directions(
    records: list[dict[str, Any]],
    terminals_by_instance: dict[str, set[str]],
    *,
    extension_length: float = 0.5,
) -> dict[tuple[str, str], CardinalDirection]:
    """Choose a deterministic, non-overlapping four-side pin-cloud expansion."""
    if extension_length <= 0:
        raise ValueError("extension_length must be positive")
    plan: dict[tuple[str, str], CardinalDirection] = {}
    for instance, terminals in terminals_by_instance.items():
        points = {
            str(record["terminal"]): (float(record["point"][0]), float(record["point"][1]))
            for record in records
            if record["instance"] == instance and record["terminal"] in terminals
        }
        if set(points) != terminals:
            raise ValueError(f"missing terminal geometry for {instance}: expected {sorted(terminals)}, observed {sorted(points)}")
        candidates = _candidate_directions(points)
        ordered = sorted(candidates, key=lambda name: (len(candidates[name]), name))
        solutions: list[dict[str, CardinalDirection]] = []

        def search(index: int, assigned: dict[str, CardinalDirection], segments: list[tuple[float, float, float, float]]) -> None:
            if index == len(ordered):
                solutions.append(dict(assigned))
                return
            name = ordered[index]
            x, y = points[name]
            for direction in candidates[name]:
                dx, dy = _OFFSETS[direction]
                segment = (x, y, x + dx * extension_length, y + dy * extension_length)
                if any(_segments_intersect(segment, existing) for existing in segments):
                    continue
                assigned[name] = direction
                search(index + 1, assigned, [*segments, segment])
                del assigned[name]

        search(0, {}, [])
        if not solutions:
            raise ValueError(f"no_feasible_direction for {instance}")
        # The balloon prefers to use separate sides before reusing one. Stable
        # cardinal ordering makes remaining symmetric choices deterministic.
        direction_order = {"left": 0, "right": 1, "down": 2, "up": 3}

        def score(solution: dict[str, CardinalDirection]) -> tuple[int, tuple[int, ...]]:
            counts = {direction: 0 for direction in direction_order}
            for direction in solution.values():
                counts[direction] += 1
            spread_cost = sum(count * count for count in counts.values())
            assignment = tuple(direction_order[solution[name]] for name in sorted(solution))
            return spread_cost, assignment

        selected = min(solutions, key=score)
        plan.update(((instance, terminal), direction) for terminal, direction in selected.items())
    return plan


def terminal_figure_read_skill(
    library: str, cell: str, instance: str, terminal: str, view: str = "schematic"
) -> str:
    """Read every candidate pin figure for one explicit saved terminal."""
    library = require_identifier(library, "library")
    cell = require_identifier(cell, "cell")
    instance = require_identifier(instance, "instance")
    terminal = require_identifier(terminal, "terminal")
    return f'''let((cv rbInst rbTerm out rbPin rbFig pinIndex figIndex)
  cv = dbOpenCellViewByType("{library}" "{cell}" "{view}" "schematic" "r")
  unless(cv error("cannot open saved schematic for terminal-figure readback"))
  rbInst = car(setof(x cv~>instances x~>name == "{instance}"))
  unless(rbInst error("instance not found"))
  rbTerm = car(setof(x rbInst~>master~>terminals x~>name == "{terminal}"))
  unless(rbTerm error("terminal not found"))
  out = nil pinIndex = 0
  foreach(rbPin rbTerm~>pins
    figIndex = 0
    foreach(rbFig rbPin~>figs
      out = cons(list(pinIndex figIndex rbPin~>objType rbPin~>bBox rbFig~>objType rbFig~>bBox) out)
      figIndex = figIndex + 1)
    pinIndex = pinIndex + 1)
  dbClose(cv)
  reverse(out))'''


def read_terminal_figures(
    client: Any, library: str, cell: str, instance: str, terminal: str
) -> list[Any]:
    """Read raw candidate pin figures for diagnosis without changing OA."""
    from virtuoso_bridge.virtuoso.skill_output import parse_sexpr

    result = client.execute_skill(
        terminal_figure_read_skill(library, cell, instance, terminal), timeout=30
    )
    if result.errors:
        raise RuntimeError(f"terminal-figure readback failed: {result.errors}")
    parsed = parse_sexpr(str(result.output or ""))
    if not isinstance(parsed, list):
        raise ValueError("terminal-figure response must be a list")
    return parsed
