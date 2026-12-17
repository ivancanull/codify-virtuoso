"""Read cell and view inventory for one explicitly named OA library."""

from __future__ import annotations

import json
from typing import Any


def library_inventory_skill(library: str) -> str:
    """Return a read-only SKILL expression for one explicitly named library."""
    return f'''let((lib out views)
  lib = ddGetObj("{library}")
  unless(lib error("library not found: {library}"))
  out = ""
  foreach(cell lib~>cells
    views = ""
    foreach(view cell~>views
      views = strcat(views view~>name " "))
    out = strcat(out cell~>name "|" views "\\n"))
  out)'''


def parse_inventory_text(raw: str) -> list[dict[str, object]]:
    """Decode the deliberately simple ``cell|view ...`` SKILL string."""
    text = raw.strip()
    if text.startswith('"') and text.endswith('"'):
        try:
            text = json.loads(text)
        except json.JSONDecodeError:
            text = text[1:-1].replace("\\n", "\n").replace('\\"', '"')
    cells: list[dict[str, object]] = []
    for line in text.splitlines():
        cell, separator, views = line.partition("|")
        if not separator or not cell:
            raise ValueError(f"unexpected inventory row: {line!r}")
        cells.append({"name": cell, "views": sorted(filter(None, views.split()))})
    return sorted(cells, key=lambda entry: str(entry["name"]))


def read_library(client: Any, library: str) -> dict[str, object]:
    """Read one library's identity, technology binding, and cell/view names."""
    info = client.library.get(library)
    result = client.execute_skill(library_inventory_skill(library), timeout=60)
    if getattr(result, "errors", None):
        raise RuntimeError(f"{library} inventory failed: {result.errors}")
    return {
        "name": info.name,
        "path": info.path,
        "technology_library": info.technology_library,
        "cells": parse_inventory_text(str(result.output or "")),
    }


def require_technology_binding(
    inventory: dict[str, object], expected_technology_library: str
) -> None:
    """Reject a library whose verified OA technology differs from the project contract."""
    observed = inventory.get("technology_library")
    if observed != expected_technology_library:
        raise RuntimeError(
            "library technology mismatch: "
            f"expected {expected_technology_library!r}, observed {observed!r} "
            f"for {inventory.get('name')!r}"
        )
