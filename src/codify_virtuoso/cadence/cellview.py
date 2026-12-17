"""Lifecycle operations on one explicit, already existing OA cellview.

These cover what a generator needs around a cellview it does not own the
in-memory state of: releasing every handle before the cellview is replaced,
running Check and Save on a cellview something else opened, and reading the
properties stamped on it.  Every operation names its library/cell/view
explicitly and never relies on GUI focus.
"""

from __future__ import annotations

from typing import Any

from .device_reader import require_identifier
from .maestro_readback import parse_skill_datum

# OA reference-counts open handles, so one dbClose may leave the cellview open.
# The release loop closes until the cellview is gone, bounded so a handle that
# keeps reappearing is reported instead of looping forever.
MAX_RELEASED_HANDLES = 32


def _identity(library: str, cell: str, view: str) -> tuple[str, str, str]:
    return (
        require_identifier(library, "library"),
        require_identifier(cell, "cell"),
        require_identifier(view, "view"),
    )


def guarded(skill: str) -> str:
    """Wrap SKILL so an error it raises comes back with its message.

    The Bridge reports an error raised inside evaluated SKILL only as a load
    failure at some line, which loses the reason -- and the reasons these
    operations refuse with are the point of refusing.
    """
    return (
        f"let((res) res = errset({skill}) "
        'if(res list("ok" car(res)) list("error" sprintf(nil "%L" errset.errset))))'
    )


def _evaluate(client: Any, skill: str, context: str, timeout: int) -> Any:
    """Evaluate guarded SKILL and return its value, raising its own error message."""
    result = client.execute_skill(guarded(skill), timeout=timeout)
    errors = getattr(result, "errors", None)
    if errors:
        raise RuntimeError(f"{context}: {errors}")
    raw = str(getattr(result, "output", "") or "").strip()
    value = parse_skill_datum(raw, context=context)
    if not (isinstance(value, list) and len(value) == 2 and value[0] in ("ok", "error")):
        raise RuntimeError(f"{context}: unexpected output {raw!r}")
    if value[0] == "error":
        raise RuntimeError(f"{context}: {value[1]}")
    return value[1]


def release_cellview_skill(
    library: str,
    cell: str,
    view: str,
    *,
    close_windows: bool = False,
    release_write_handles: bool = False,
) -> str:
    """Build the release loop for every open handle on one cellview.

    A handle with unsaved changes is somebody's work and always stops the
    release.  Windows showing the cellview are closed only when
    ``close_windows`` is set, and an unmodified write handle is released only
    when ``release_write_handles`` is set; otherwise either one stops it too.
    """
    library, cell, view = _identity(library, cell, view)
    # A cellview carries no reliable list of its windows (cv~>hiWindows reads
    # nil even while one shows it), so they are found from the window list.
    # Closing a window can free the cellview object it showed, so after closing
    # windows the loop looks the cellview up again instead of using the old one.
    window_clause = (
        "foreach(w shown hiCloseWindow(w))"
        if close_windows
        else 'error("cellview is displayed in a window")'
    )
    write_clause = (
        ""
        if release_write_handles
        else '(cv~>mode != "r" error("cellview is open for write"))'
    )
    return f'''let((cv released windows shown passes)
  released = 0
  windows = 0
  passes = 0
  foreach(cv dbGetOpenCellViews()
    when(cv~>libName == "{library}" && cv~>cellName == "{cell}" && cv~>viewName == "{view}"
      when(cv~>modified error("cellview has unsaved changes"))))
  while(cv = dbFindOpenCellViewByName("{library}" "{cell}" "{view}")
    passes = passes + 1
    when(passes > {MAX_RELEASED_HANDLES} error("cellview is still open after releasing handles"))
    shown = setof(w hiGetWindowList() w~>cellView == cv)
    if(shown then
      when(cv~>modified error("cellview has unsaved changes"))
      windows = windows + length(shown)
      {window_clause}
    else
      cond(
        (cv~>modified error("cellview has unsaved changes"))
        {write_clause}
        (t unless(dbClose(cv) error("cellview close failed"))))
      released = released + 1))
  list(released windows))'''


def release_cellview(
    client: Any,
    library: str,
    cell: str,
    view: str,
    *,
    close_windows: bool = False,
    release_write_handles: bool = False,
) -> dict[str, Any]:
    """Close every open handle on one cellview so it can be replaced or deleted."""
    value = _evaluate(
        client,
        release_cellview_skill(
            library, cell, view,
            close_windows=close_windows,
            release_write_handles=release_write_handles,
        ),
        f"release {library}/{cell}/{view}",
        timeout=60,
    )
    released, windows = parse_release_output(value)
    return {
        "target": {"library": library, "cell": cell, "view": view},
        "handles_released": released,
        "windows_closed": windows if close_windows else 0,
    }


def parse_release_output(value: Any) -> tuple[int, int]:
    """Read the (handles windows) counts the release loop returns."""
    if not (isinstance(value, list) and len(value) == 2):
        raise RuntimeError(f"unexpected cellview release output: {value!r}")
    return int(value[0]), int(value[1])


def check_and_save_skill(library: str, cell: str, view: str) -> str:
    """Build Check and Save for one schematic-type cellview.

    An in-memory copy -- for example one a generator opened in a window -- is
    checked and saved in place, so the saved cellview is the one on screen and
    no extra handle is left behind.  Otherwise the cellview is opened for
    append, checked, saved and closed again.
    """
    library, cell, view = _identity(library, cell, view)
    return f'''let((cv opened result)
  cv = dbFindOpenCellViewByName("{library}" "{cell}" "{view}")
  when(cv && cv~>mode == "r" error("cellview is open read-only; it cannot be saved"))
  unless(cv
    cv = dbOpenCellViewByType("{library}" "{cell}" "{view}" "schematic" "a")
    unless(cv error("cellview cannot be opened for append"))
    opened = t)
  result = schCheck(cv)
  unless(dbSave(cv) error("dbSave failed"))
  when(opened dbClose(cv))
  list(car(result) cadr(result) if(opened "reopened" "in_memory")))'''


def check_and_save_cellview(client: Any, library: str, cell: str, view: str) -> dict[str, Any]:
    """Run schCheck and dbSave on one cellview and report the check's counts.

    Errors and warnings are returned, not raised: whether a warning is
    acceptable belongs to the caller's gate.
    """
    value = _evaluate(
        client, check_and_save_skill(library, cell, view),
        f"check and save {library}/{cell}/{view}", timeout=120,
    )
    if not (isinstance(value, list) and len(value) == 3):
        raise RuntimeError(f"unexpected check-and-save output: {value!r}")
    return {
        "target": {"library": library, "cell": cell, "view": view},
        "check": "schCheck",
        "save": "dbSave",
        "errors": int(value[0]),
        "warnings": int(value[1]),
        "handle": value[2],
    }


def cellview_properties_skill(library: str, cell: str, view: str) -> str:
    """Build a read-only query for the properties stamped on one cellview.

    String values come back verbatim; any other value comes back in its SKILL
    printed form, so a list-valued property is recorded rather than dropped.
    """
    library, cell, view = _identity(library, cell, view)
    return f'''let((cv found out)
  cv = dbFindOpenCellViewByName("{library}" "{cell}" "{view}")
  found = cv
  unless(cv cv = dbOpenCellViewByType("{library}" "{cell}" "{view}" nil "r"))
  unless(cv error("cellview cannot be opened"))
  out = mapcar(lambda((p) list(p~>name
    if(stringp(p~>value) p~>value sprintf(nil "%L" p~>value)))) cv~>prop)
  unless(found dbClose(cv))
  out)'''


def read_cellview_properties(client: Any, library: str, cell: str, view: str) -> dict[str, str]:
    """Read one cellview's properties as a name-to-value mapping."""
    return parse_cellview_properties(_evaluate(
        client, cellview_properties_skill(library, cell, view),
        f"read properties of {library}/{cell}/{view}", timeout=60,
    ))


def parse_cellview_properties(value: Any) -> dict[str, str]:
    """Parse the (name value) pairs the property query returns."""
    if value is None:
        return {}
    if not isinstance(value, list):
        raise RuntimeError(f"unexpected cellview property output: {value!r}")
    properties: dict[str, str] = {}
    for item in value:
        if not (isinstance(item, list) and len(item) == 2
                and all(isinstance(part, str) for part in item)):
            raise RuntimeError(f"unexpected cellview property entry: {item!r}")
        properties[item[0]] = item[1]
    return properties
