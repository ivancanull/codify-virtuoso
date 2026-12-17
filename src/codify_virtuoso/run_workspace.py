"""Create immutable external experiment runs from one configured inventory."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import re
from typing import Any

from .config import ProjectConfig


_IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


@dataclass(frozen=True)
class RunWorkspace:
    """One external run directory and its local registry record."""

    run_id: str
    run_dir: Path
    inventory_path: Path
    registry_record: Path


def initialize_run(
    config: ProjectConfig,
    *,
    run_id: str,
) -> RunWorkspace:
    """Create a fresh run after deriving its cell index from the configured inventory."""
    _require_identifier(run_id, "run_id")
    run_dir = config.run_root / run_id
    inventory_path = config.inventory_path
    registry_root = config.local_run_registry_root
    registry_record = registry_root / f"{run_id}.json"
    if registry_record.exists():
        raise FileExistsError(f"refusing to overwrite local run mapping: {registry_record}")
    if run_dir.exists():
        raise FileExistsError(f"refusing to reuse run directory: {run_dir}")
    if not inventory_path.is_file():
        raise FileNotFoundError(f"configured library inventory does not exist: {inventory_path}")

    inventory = json.loads(inventory_path.read_text())
    cell_index = extract_cell_index(inventory, inventory_path)
    workspace = RunWorkspace(
        run_id=run_id,
        run_dir=run_dir,
        inventory_path=inventory_path,
        registry_record=registry_record,
    )
    record: dict[str, object] = {
        "schema_version": "0.1",
        "status": "running",
        "run_id": run_id,
        "run_dir": str(run_dir),
        "inventory": str(inventory_path),
        "cell_index": str(run_dir / "cell-index.json"),
        "created_at_utc": datetime.now(UTC).isoformat(),
    }
    registry_root.mkdir(parents=True, exist_ok=True)
    _write_json(registry_record, record)
    try:
        run_dir.mkdir(parents=True, exist_ok=False)
        for name in ("results", "cell-information"):
            (run_dir / name).mkdir()
        _write_json(run_dir / "run.json", record)
        _write_json(run_dir / "cell-index.json", cell_index)
    except Exception as error:
        record.update({"status": "failed", "error": {"type": type(error).__name__, "message": str(error)}})
        _write_json(registry_record, record)
        raise
    record["status"] = "ready"
    _write_json(registry_record, record)
    _write_json(run_dir / "run.json", record)
    return workspace


def initialize_evidence_directory(evidence_dir: Path) -> Path:
    """Allocate one caller-selected, non-overwriting L2 evidence directory."""
    resolved = evidence_dir.resolve()
    if resolved.exists():
        raise FileExistsError(f"refusing to overwrite evidence directory: {resolved}")
    resolved.mkdir(parents=True, exist_ok=False)
    return resolved


def extract_cell_index(inventory: dict[str, Any], inventory_path: Path) -> dict[str, object]:
    """Reduce the configured inventory to cell/view facts available for a run."""
    libraries = inventory.get("libraries")
    if not isinstance(libraries, list):
        raise ValueError("capture inventory requires a libraries list")
    indexed_libraries: list[dict[str, object]] = []
    for library in libraries:
        if not isinstance(library, dict) or not isinstance(library.get("name"), str):
            raise ValueError("capture inventory contains an invalid library")
        cells = library.get("cells")
        if not isinstance(cells, list):
            raise ValueError(f"capture inventory library {library['name']!r} requires cells")
        indexed_cells: list[dict[str, object]] = []
        for cell in cells:
            if not isinstance(cell, dict) or not isinstance(cell.get("name"), str):
                raise ValueError(f"capture inventory library {library['name']!r} contains an invalid cell")
            views = cell.get("views")
            if not isinstance(views, list) or not all(isinstance(view, str) for view in views):
                raise ValueError(f"capture inventory cell {cell['name']!r} requires string views")
            indexed_cells.append({"name": cell["name"], "views": sorted(views)})
        indexed_libraries.append(
            {
                "name": library["name"],
                "path": library.get("path"),
                "technology_library": library.get("technology_library"),
                "cells": sorted(indexed_cells, key=lambda item: str(item["name"])),
            }
        )
    return {
        "schema_version": "0.1",
        "source_inventory": str(inventory_path),
        "source_inventory_sha256": hashlib.sha256(inventory_path.read_bytes()).hexdigest(),
        "libraries": sorted(indexed_libraries, key=lambda item: str(item["name"])),
    }


def _require_identifier(value: str, field: str) -> None:
    if not _IDENTIFIER.fullmatch(value):
        raise ValueError(f"{field} must contain only letters, digits, '.', '_' or '-'")


def _write_json(path: Path, value: dict[str, object]) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
