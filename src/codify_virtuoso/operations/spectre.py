"""Standalone Spectre campaign of one design: export the saved-Maestro tests once, run flat coordinates.

The campaign and coordinate manifests are filenames in the cell's design directory; the run root is
`<raw run root>/<run id>`. The evidence records are written by `standalone_spectre_runner.run_campaign`.
"""

from __future__ import annotations

from pathlib import Path
import time

from ..cadence.standalone_spectre_runner import run_campaign
from ..workspace.project import Workspace


FINISHED = {"completed", "completed_with_failures"}


def utc_ns() -> str:
    """UTC with nanoseconds, so every automatic request is a fresh identity."""
    seconds, fraction = divmod(time.time_ns(), 10**9)
    return time.strftime("%Y%m%dT%H%M%S", time.gmtime(seconds)) + f"{fraction:09d}Z"


def campaign_inputs(ws: Workspace, cell: str, *, run_id: str | None = None, manifest_file: str | None = None,
                    coordinates_file: str | None = None) -> dict[str, object]:
    """The explicit campaign identity: both manifests (which must exist) and a fresh run ID."""
    cell = ws.name(cell)
    manifest = ws.design_file(cell, manifest_file, default_key="spectre_manifest")
    coordinates = ws.design_file(cell, coordinates_file, default_key="spectre_coordinates")
    if run_id is None:
        run_id = ws.text("spectre_campaign_run_id", cell=cell, utc_ns=utc_ns())
    return {"cell": cell, "manifest": str(manifest), "coordinates": str(coordinates),
            "run_id": ws.name(run_id, "run ID")}


def plan_campaign(ws: Workspace, cell: str, **names: str | None) -> dict[str, object]:
    """Validate both manifests, the runtime fragment and the fresh run root offline; run nothing."""
    inputs = campaign_inputs(ws, cell, **names)
    preview = run_campaign(config=ws.config, campaign_path=Path(inputs["manifest"]),
                           coordinates_path=Path(inputs["coordinates"]), run_id=inputs["run_id"], apply=False)
    preview.pop("status")
    return {**inputs, **preview, "steps": ["l2_readback", "export_source_decks", "run_coordinates"]}


def campaign(ws: Workspace, cell: str, **names: str | None) -> dict[str, object]:
    """Export the named saved-Maestro tests and run every coordinate as retained standalone Spectre jobs."""
    inputs = campaign_inputs(ws, cell, **names)
    record = run_campaign(config=ws.config, campaign_path=Path(inputs["manifest"]),
                          coordinates_path=Path(inputs["coordinates"]), run_id=inputs["run_id"], apply=True)
    return {**inputs, **record}
