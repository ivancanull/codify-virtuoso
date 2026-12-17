"""Copy explicitly selected OA cellviews through Cadence database APIs."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Iterable

from .device_reader import require_identifier
from .library_reader import read_library
from .view_delete import view_exists_skill


@dataclass(frozen=True)
class CellViewCopy:
    """One source cellview copied into a target library.

    The view name is carried over unchanged. The cell name is too unless
    ``target_cell`` names a different one, which is what a copy within a single
    library needs: the same layout serving a second cell.
    """

    cell: str
    view: str
    view_type: str
    target_cell: str | None = None

    @property
    def destination_cell(self) -> str:
        return self.target_cell or self.cell


def _require_library_name(value: str, field: str) -> str:
    """Accept Cadence library names such as ``1PDKLIB`` without allowing SKILL injection."""
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_]+", value):
        raise ValueError(f"{field} must be an OA library name")
    return value


def _copy_view_skill(
    source_library: str,
    target_library: str,
    copy: CellViewCopy,
) -> str:
    source_library = _require_library_name(source_library, "source library")
    target_library = _require_library_name(target_library, "target library")
    cell = require_identifier(copy.cell, "cell")
    target_cell = require_identifier(copy.destination_cell, "target cell")
    view = require_identifier(copy.view, "view")
    view_type = require_identifier(copy.view_type, "view type")
    if source_library == target_library and cell == target_cell:
        raise ValueError(
            "a copy onto itself is not a copy: name a different target library "
            "or a different target cell"
        )
    return f'''let((sourceCv copiedCv)
  when(ddGetObj("{target_library}" "{target_cell}" "{view}")
    error("target OA cellview already exists: {target_library}/{target_cell}/{view}"))
  sourceCv = dbOpenCellViewByType("{source_library}" "{cell}" "{view}" "{view_type}" "r")
  unless(sourceCv error("source OA cellview not found: {source_library}/{cell}/{view}"))
  copiedCv = dbCopyCellView(sourceCv "{target_library}" "{target_cell}" "{view}" nil nil nil)
  unless(copiedCv error("target OA cellview copy failed: {target_library}/{target_cell}/{view}"))
  unless(dbClose(copiedCv) error("target OA cellview close failed"))
  unless(dbClose(sourceCv) error("source OA cellview close failed"))
  t)'''


def _view_exists(client: Any, library: str, cell: str, view: str) -> bool:
    result = client.execute_skill(view_exists_skill(library, cell, view), timeout=30)
    if getattr(result, "errors", None):
        raise RuntimeError(f"OA view lookup failed: {result.errors}")
    return str(getattr(result, "output", "")).strip().strip('"') == "t"


def bind_and_copy_cellviews(
    client: Any,
    *,
    source_library: str,
    target_library: str,
    technology_library: str,
    copies: Iterable[CellViewCopy],
) -> dict[str, object]:
    """Bind a fresh target library and copy each declared view without overwrite."""
    source_library = _require_library_name(source_library, "source library")
    target_library = _require_library_name(target_library, "target library")
    technology_library = _require_library_name(technology_library, "technology library")
    copies = tuple(copies)
    if not copies:
        raise ValueError("at least one OA cellview copy is required")

    target = client.library.get(target_library)
    observed_technology = target.technology_library
    if observed_technology is None:
        observed_technology = client.library.set_technology_library(
            target_library, technology_library
        )
    if observed_technology != technology_library:
        raise RuntimeError(
            f"target technology mismatch: expected {technology_library!r}, "
            f"observed {observed_technology!r}"
        )

    copied: list[dict[str, str]] = []
    for copy in copies:
        if _view_exists(client, target_library, copy.destination_cell, copy.view):
            raise FileExistsError(
                f"refusing to overwrite target OA cellview: "
                f"{target_library}/{copy.destination_cell}/{copy.view}"
            )
        result = client.execute_skill(
            _copy_view_skill(source_library, target_library, copy), timeout=120
        )
        if getattr(result, "errors", None):
            raise RuntimeError(
                f"OA copy failed for {copy.cell}/{copy.view}: {result.errors}"
            )
        if not _view_exists(client, target_library, copy.destination_cell, copy.view):
            raise RuntimeError(
                f"target OA cellview is absent after copy: "
                f"{target_library}/{copy.destination_cell}/{copy.view}"
            )
        copied.append({"cell": copy.cell, "target_cell": copy.destination_cell,
                       "view": copy.view, "view_type": copy.view_type})

    return {
        "source_library": source_library,
        "target_library": target_library,
        "technology_library": observed_technology,
        "copied_views": copied,
        "target_inventory": read_library(client, target_library),
    }
