"""Save an image of one saved schematic: open a read-only window, fit, capture, and close it unless asked to keep it."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .device_reader import require_identifier


def _window(number: int) -> str:
    return f"let((w) foreach(x hiGetWindowList() when(x~>windowNum=={int(number)} w=x)) w)"


def capture_schematic_image(client: Any, library: str, cell: str, view: str, output: Path,
                            width: int = 1800, height: int = 1100, keep_open: bool = False) -> dict[str, Any]:
    require_identifier(library, "library")
    require_identifier(cell, "cell")
    require_identifier(view, "view")
    opened = client.execute_skill(
        f'geOpen(?lib "{library}" ?cell "{cell}" ?view "{view}" ?mode "r")~>windowNum', timeout=60)
    if opened.errors or not str(opened.output or "").strip().isdigit():
        raise RuntimeError(f"cannot open {library}/{cell}/{view} read-only: {opened.errors or opened.output}")
    number = int(str(opened.output).strip())
    record: dict[str, Any] = {"window": number}
    try:
        mode = client.execute_skill(f"{_window(number)}~>cellView~>mode", timeout=20)
        record["cellview_mode"] = str(mode.output or "").strip().strip('"')
        # Redraw after resizing so the fit uses the final window size (a fresh build's window
        # could otherwise keep its default zoom).
        for expr in (f"hiResizeWindow({_window(number)} list(0:0 {int(width)}:{int(height)}))", "hiRedraw()",
                     f"hiZoomAbsoluteScale({_window(number)} 0.9)", "hiRedraw()"):
            result = client.execute_skill(expr, timeout=30)
            if result.errors:
                raise RuntimeError(f"window setup failed: {result.errors}")
        shot = client.screenshot(output, target=number, timeout=60)
        if shot.errors:
            raise RuntimeError(f"screenshot failed: {shot.errors}")
        record["image"] = str(output)
    finally:
        if keep_open:  # leave the read-only window for the user to inspect
            record["closed"] = False
        else:
            closed = client.execute_skill(f"hiCloseWindow({_window(number)})", timeout=30)
            record["closed"] = not closed.errors
    return record
