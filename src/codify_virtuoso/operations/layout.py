"""Read-only layout capture: the evaluated layout PCell of explicit PDK devices as compact JSON.

For each device: base-cell CDF parameters, then the PCell evaluated at its own defaults (and at each
explicit parameter set): evaluation status, instance box, terminals with pin figures, layer-purpose
pairs, and the flattened shapes in the instance frame. Devices are placed one at a time in a scratch
layout cellview opened in mode "s" in an explicit library attached to the PDK technology; the
cellview is purged after every read and never saved.

Writes one <cell>.json per device and layout-index.json into the output directory and refuses to
replace any existing file there. A PCell that refuses its parameters is a recorded result, not a
failure.
"""

from __future__ import annotations

from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import sys
import time

from ..cadence.device_reader import require_identifier
from ..cadence.layout_reader import DEFAULT_MARKER_LAYER, capture_device, read_preflight, require_preflight
from ..workspace.project import Workspace


SCHEMA_VERSION = "0.1"
INDEX_NAME = "layout-index.json"  # a hyphen cannot occur in a cell name, so no <cell>.json collides
TOOL = Path(__file__).resolve()


def load_parameter_sets(path: Path | None) -> dict[str, list[dict[str, object]]]:
    if path is None:
        return {}
    content = json.loads(path.read_text())
    if not isinstance(content, dict):
        raise ValueError("parameter sets must be a JSON object keyed by cell")
    for cell, sets in content.items():
        require_identifier(cell, "cell")
        if not isinstance(sets, list) or any(
            not isinstance(item, dict) or not isinstance(item.get("name"), str) or not isinstance(item.get("values"), dict)
            for item in sets
        ):
            raise ValueError(f"parameter sets for {cell} must be a list of {{name, values}}")
    return content


def inventory_dir(ws: Workspace, set_name: str) -> Path:
    """The named device set's folder (today: vdraw/symbols/_layout/<set>)."""
    set_name = ws.name(set_name, "inventory set")
    return ws.path("layout_inventory_dir", cell=set_name, set=set_name, workspace_root=ws.root)


def plan_inventory(ws: Workspace, *, output_dir: Path, library: str, technology: str, scratch_library: str,
                   scratch_cell: str, cells: list[str] | None, parameter_sets: Path | None = None,
                   marker_layer: str = DEFAULT_MARKER_LAYER) -> dict[str, object]:
    """Validate names and parameter sets offline; refuse any existing output file."""
    require_identifier(library, "library")
    require_identifier(scratch_library, "library")
    require_identifier(scratch_cell, "cell")
    output_dir = output_dir.resolve()
    load_parameter_sets(parameter_sets)
    selected = list(dict.fromkeys(require_identifier(cell, "cell") for cell in cells)) if cells else None
    _require_new([output_dir / INDEX_NAME, *(output_dir / f"{cell}.json" for cell in selected or [])])
    return {"output_dir": str(output_dir), "index": str(output_dir / INDEX_NAME), "library": library,
            "technology": technology, "scratch": {"library": scratch_library, "cell": scratch_cell},
            "selection": "explicit" if selected else "all_layout_cells", "cells": selected,
            "parameter_sets": str(parameter_sets) if parameter_sets else None, "marker_layer": marker_layer}


def capture_inventory(ws: Workspace, *, output_dir: Path, library: str, technology: str, scratch_library: str,
                      scratch_cell: str, cells: list[str] | None, parameter_sets: Path | None = None,
                      marker_layer: str = DEFAULT_MARKER_LAYER) -> dict[str, object]:
    """Capture every selected device; one device's read error is recorded and does not hide the others."""
    plan = plan_inventory(ws, output_dir=output_dir, library=library, technology=technology,
                          scratch_library=scratch_library, scratch_cell=scratch_cell, cells=cells,
                          parameter_sets=parameter_sets, marker_layer=marker_layer)
    output_dir = Path(plan["output_dir"])
    sets = load_parameter_sets(parameter_sets)
    all_layout_cells = plan["cells"] is None

    session = ws.session()
    facts = read_preflight(session.client, pdk_library=library, scratch_library=scratch_library, scratch_cell=scratch_cell)
    require_preflight(facts, expected_technology=technology)
    if all_layout_cells:
        cells = facts["layout_cells"]
    else:
        cells = plan["cells"]
        missing = sorted(set(cells) - set(facts["layout_cells"]))
        if missing:
            raise RuntimeError(f"cells without a layout view in {library}: {missing}")
    unknown = sorted(set(sets) - set(cells))
    if unknown:
        raise ValueError(f"parameter sets name unselected cells: {unknown}")
    _require_new([output_dir / f"{cell}.json" for cell in cells])

    output_dir.mkdir(parents=True, exist_ok=True)
    index_path = output_dir / INDEX_NAME
    captured_at = datetime.now(UTC).isoformat()
    tool = {"path": str(TOOL), "sha256": hashlib.sha256(TOOL.read_bytes()).hexdigest()}
    index: dict[str, object] = {
        "schema_version": SCHEMA_VERSION,
        "kind": "pdk_layout_inventory",
        "status": "running",
        "captured_at_utc": captured_at,
        "library": library,
        "technology": technology,
        "scratch": {"library": scratch_library, "cell": scratch_cell, "mode": "s", "saved": False},
        "selection": "all_layout_cells" if all_layout_cells else "explicit",
        "marker_layer": marker_layer,
        "bridge": session.evidence,
        "tool": tool,
        "devices": [],
    }
    _write_new(index_path, index)

    devices: list[dict[str, object]] = []
    started = time.monotonic()
    try:
        for cell in cells:
            began = time.monotonic()
            try:
                record = capture_device(session.client, pdk_library=library, cell=cell, scratch_library=scratch_library,
                                        scratch_cell=scratch_cell, parameter_sets=sets.get(cell, []),
                                        marker_layer=marker_layer)
            except Exception as error:  # one device's read error must not hide the others
                record = {"source": {"library": library, "cell": cell, "view": "layout"}, "status": "failed",
                          "error": f"{type(error).__name__}: {error}", "evaluations": []}
            seconds = round(time.monotonic() - began, 3)
            record.update({
                "schema_version": SCHEMA_VERSION,
                "kind": "pdk_layout_device",
                "captured_at_utc": captured_at,
                "technology": technology,
                "scratch": index["scratch"],
                "marker_layer": marker_layer,
                "tool": tool,
                "read_seconds": seconds,
            })
            digest = _write_new(output_dir / f"{cell}.json", record)
            devices.append({
                "cell": cell,
                "file": f"{cell}.json",
                "sha256": digest,
                "status": record["status"],
                "evaluations": [{"name": item["name"], "status": item["status"], "messages": item.get("messages", [])}
                                for item in record["evaluations"]],
                "error": record.get("error"),
                "read_seconds": seconds,
            })
            print(f"{cell}: {record['status']} ({seconds:.1f} s)", file=sys.stderr)
        index["status"] = "completed"
    except BaseException as error:
        index["status"] = "interrupted"
        index["error"] = f"{type(error).__name__}: {error}"
        raise
    finally:
        counts: dict[str, int] = {}
        for device in devices:
            counts[str(device["status"])] = counts.get(str(device["status"]), 0) + 1
        index.update({
            "devices": devices,
            "counts": dict(sorted(counts.items())),
            "total_seconds": round(time.monotonic() - started, 3),
            "finished_at_utc": datetime.now(UTC).isoformat(),
        })
        index_path.write_text(json.dumps(index, indent=1, sort_keys=True) + "\n")

    failed = [device["cell"] for device in devices
              if device["status"] == "failed" or any(item["status"] == "failed" for item in device["evaluations"])]
    return {"status": "completed" if not failed else "completed_with_failures", "index": str(index_path),
            "counts": index["counts"], "total_seconds": index["total_seconds"], "failed_cells": failed}


def _require_new(paths: list[Path]) -> None:
    existing = [str(path) for path in paths if path.exists()]
    if existing:
        raise FileExistsError(f"refusing to overwrite existing output: {existing}")


def _write_new(path: Path, content: dict[str, object]) -> str:
    text = json.dumps(content, indent=1, sort_keys=True) + "\n"
    with path.open("x") as handle:
        handle.write(text)
    return hashlib.sha256(text.encode()).hexdigest()
