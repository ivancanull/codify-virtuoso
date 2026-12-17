"""Calibre signoff of one OA cell: full DRC/LVS/PEX run, batch DRC/LVS check, Calibre View generation.

Each function writes the same `manifest.json` evidence record its old script wrote. The `plan_*`
functions name every input and output without touching OA, Calibre or the run root.
"""

from __future__ import annotations

from datetime import UTC, datetime
import json
from pathlib import Path
import shutil

from ..cadence.calibre_view import OPEN_MODES, generate_calibre_view
from ..cadence.signoff import CHECK_STAGES, check_manifest, check_passed, run_drc_lvs_check, run_signoff, validate_manifest
from ..session import connect_verified
from ..workspace.project import Workspace
from . import OperationFailed, write_json


EVIDENCE_NAME = "manifest.json"
SUMMARY_NAME = "summary.json"
CHECK_KIND = "drc_lvs_check"


def _fields(ws: Workspace) -> dict[str, object]:
    return {"run_root": ws.config.run_root, "workspace_root": ws.root}


def default_cds_lib(ws: Workspace) -> Path:
    """The cds.lib next to the writable OA library (what run_signoff.py and every check caller used)."""
    return Path(ws.config.library.oa_root).parent / "cds.lib"


# ---- full signoff (DRC, LVS, PEX) ---------------------------------------------------------------


def plan_signoff_run(ws: Workspace, cell: str, run_id: str | None = None,
                     manifest_file: str | None = None) -> dict[str, object]:
    manifest_path = ws.design_file(cell, manifest_file, default_key="signoff_manifest")
    run_id = ws.name(run_id or ws.text("signoff_run_id", cell=cell), "run ID")
    run_dir = ws.path("signoff_run_dir", cell=cell, run_id=run_id, **_fields(ws))
    Workspace.fresh(run_dir)
    manifest = validate_manifest(json.loads(manifest_path.read_text()))
    return {"cell": cell, "run_id": run_id, "manifest": str(manifest_path), "run_dir": str(run_dir),
            "cds_lib": str(default_cds_lib(ws)), "oa": manifest["oa"],
            "enabled_stages": [name for name, stage in manifest["stages"].items() if stage.get("enabled")]}


def signoff_run(ws: Workspace, cell: str, run_id: str | None = None,
                manifest_file: str | None = None) -> dict[str, object]:
    """Export the OA views and run every enabled Calibre stage into one fresh run directory."""
    plan = plan_signoff_run(ws, cell, run_id, manifest_file)
    manifest_path = Path(plan["manifest"])
    run_dir = Path(plan["run_dir"])
    manifest = validate_manifest(json.loads(manifest_path.read_text()))
    cds_lib = default_cds_lib(ws)

    run_dir.mkdir(parents=True)
    record_path = run_dir / EVIDENCE_NAME
    record: dict[str, object] = {
        "schema_version": "0.1",
        "status": "running",
        "started_at_utc": datetime.now(UTC).isoformat(),
        "signoff_manifest": str(manifest_path.resolve()),
        "signoff_manifest_content": manifest,
        "cds_lib": str(cds_lib),
    }
    write_json(record_path, record)
    try:
        session = connect_verified(ws.config, library_name=manifest["oa"]["library"])
        record["bridge"] = session.evidence
        result = run_signoff(session.client, manifest=manifest, run_dir=run_dir, cds_lib=cds_lib)
        record["signoff"] = result
        record["status"] = result["status"]
    except BaseException as error:
        _failed(record, record_path, error, run_dir)
    record["finished_at_utc"] = datetime.now(UTC).isoformat()
    write_json(record_path, record)
    return {"status": record["status"], "cell": cell, "run_id": plan["run_id"], "run_dir": str(run_dir),
            "evidence": str(record_path), "failed_stages": record["signoff"]["failed_stages"]}


# ---- batch DRC/LVS check (no Virtuoso session) ----------------------------------------------------


def plan_check(ws: Workspace, cell: str, *, manifest_file: str | None = None, library: str | None = None,
               layout_view: str | None = None, schematic_view: str | None = None,
               stages: list[str] | None = None, cds_lib: Path | None = None,
               replace: bool = False) -> dict[str, object]:
    """Resolve the effective check: manifest, OA identity, fixed run folder and verdict file."""
    manifest_path = ws.design_file(cell, manifest_file, default_key="signoff_check_manifest")
    manifest = json.loads(manifest_path.read_text())
    stages = list(stages or CHECK_STAGES)
    layout_view = layout_view or (manifest.get("oa") or {}).get("layout_view")
    if not layout_view:
        raise ValueError("no layout view: pass --layout-view or declare oa.layout_view in the manifest")
    layout_view = ws.view(layout_view)
    overrides = {"library": ws.name(library or ws.config.library.name, "library"), "cell": cell,
                 "layout_view": layout_view}
    if schematic_view:
        overrides["schematic_view"] = ws.view(schematic_view)
    run_dir = ws.path("signoff_check_run_dir", cell=cell, layout_view=layout_view, **_fields(ws)).resolve()
    effective = check_manifest(manifest, run_id=run_dir.name, stages=stages, oa_overrides=overrides)
    verdict = ws.path("signoff_verdict", cell=cell, layout_view=layout_view, **_fields(ws))
    cds_lib = (cds_lib or default_cds_lib(ws)).resolve()

    if run_dir.exists():
        if not replace:
            raise FileExistsError(f"refusing to reuse an existing run directory: {run_dir}")
        earlier = run_dir / EVIDENCE_NAME
        if not earlier.is_file() or json.loads(earlier.read_text()).get("kind") != CHECK_KIND:
            raise FileExistsError(f"--replace only replaces an earlier {CHECK_KIND} run: {run_dir}")
    if verdict.exists() and not replace:
        raise FileExistsError(f"refusing to overwrite an existing verdict: {verdict}")
    if not cds_lib.is_file():
        raise FileNotFoundError(f"cds.lib is absent: {cds_lib}")
    return {"cell": cell, "manifest": str(manifest_path), "effective_oa": effective["oa"], "stages": stages,
            "cds_lib": str(cds_lib), "run_dir": str(run_dir), "verdict": str(verdict),
            "replaces_run_dir": run_dir.exists(), "replaces_verdict": verdict.exists()}


def check(ws: Workspace, cell: str, *, manifest_file: str | None = None, library: str | None = None,
          layout_view: str | None = None, schematic_view: str | None = None,
          stages: list[str] | None = None, cds_lib: Path | None = None,
          replace: bool = False) -> dict[str, object]:
    """Calibre DRC and LVS in batch into the cell/view's one fixed run folder; one JSON verdict.

    The verdict (the run's summary.json) is also written to the cell's design package. A replaced
    verdict that had not passed is kept under `signoff/earlier/` rather than overwritten.
    """
    plan = plan_check(ws, cell, manifest_file=manifest_file, library=library, layout_view=layout_view,
                      schematic_view=schematic_view, stages=stages, cds_lib=cds_lib, replace=replace)
    manifest_path = Path(plan["manifest"])
    run_dir = Path(plan["run_dir"])
    verdict_path = Path(plan["verdict"])
    cds_lib = Path(plan["cds_lib"])
    stages = plan["stages"]
    manifest = check_manifest(json.loads(manifest_path.read_text()), run_id=run_dir.name, stages=stages,
                              oa_overrides=plan["effective_oa"])

    if run_dir.exists():
        shutil.rmtree(run_dir)
    run_dir.mkdir(parents=True)
    record_path = run_dir / EVIDENCE_NAME
    record: dict[str, object] = {
        "schema_version": "0.1",
        "kind": CHECK_KIND,
        "status": "running",
        "started_at_utc": datetime.now(UTC).isoformat(),
        "signoff_manifest": str(manifest_path.resolve()),
        "effective_manifest": manifest,
        "cds_lib": str(cds_lib),
        "stages_requested": stages,
    }
    write_json(record_path, record)
    try:
        result = run_drc_lvs_check(manifest=manifest, run_dir=run_dir, cds_lib=cds_lib)
        record["result"] = result
        record["status"] = "completed"
    except BaseException as error:
        _failed(record, record_path, error, run_dir)
    record["finished_at_utc"] = datetime.now(UTC).isoformat()
    write_json(record_path, record)

    summary = {
        "passed": check_passed(result["checks"]),
        "library": manifest["oa"]["library"],
        "cell": manifest["oa"]["cell"],
        "layout_view": manifest["oa"].get("layout_view"),
        "schematic_view": manifest["oa"].get("schematic_view"),
        "checked_at_utc": record["finished_at_utc"],
        "run_id": run_dir.name,
        "run_dir": str(run_dir),
        "evidence": str(record_path),
        **result["checks"],
    }
    write_json(run_dir / SUMMARY_NAME, summary)

    earlier = None
    if verdict_path.is_file() and not json.loads(verdict_path.read_text()).get("passed"):
        earlier = ws.path("signoff_verdict_earlier", cell=cell, layout_view=plan["effective_oa"]["layout_view"],
                          utc=ws.utc(), **_fields(ws))
        earlier.parent.mkdir(parents=True, exist_ok=True)
        verdict_path.rename(Workspace.fresh(earlier))
    verdict_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(run_dir / SUMMARY_NAME, verdict_path)
    return {"status": "passed" if summary["passed"] else "not_passed", **summary,
            "verdict": str(verdict_path), "earlier_verdict": str(earlier) if earlier else None}


# ---- Calibre View from a CALIBREVIEW PEX netlist ------------------------------------------------


def plan_calibre_view(ws: Workspace, cell: str, *, netlist: Path, cellmap: Path, view: str = "calibre",
                      library: str | None = None, open_mode: str = "don't_open",
                      replace: bool = False) -> dict[str, object]:
    if open_mode not in OPEN_MODES:
        raise ValueError(f"open mode must be one of {OPEN_MODES}")
    view = ws.view(view)
    library = ws.name(library or ws.config.library.name, "library")
    run_dir = Workspace.fresh(ws.path("calibre_view_run_dir", cell=cell, view=view, **_fields(ws)))
    for label, path in (("netlist", netlist), ("cellmap", cellmap)):
        if not path.is_file():
            raise FileNotFoundError(f"{label} does not exist: {path}")
    return {"cell": cell, "library": library, "view": view, "netlist": str(netlist), "cellmap": str(cellmap),
            "open_mode": open_mode, "replace_view": replace, "run_dir": str(run_dir)}


def calibre_view(ws: Workspace, cell: str, *, netlist: Path, cellmap: Path, view: str = "calibre",
                 library: str | None = None, open_mode: str = "don't_open",
                 replace: bool = False, check_and_save: bool = True) -> dict[str, object]:
    """Generate one Calibre View inside Virtuoso; `replace` releases and deletes an existing view first."""
    plan = plan_calibre_view(ws, cell, netlist=netlist, cellmap=cellmap, view=view, library=library,
                             open_mode=open_mode, replace=replace)
    run_dir = Path(plan["run_dir"])
    run_dir.mkdir(parents=True)
    record_path = run_dir / EVIDENCE_NAME
    record: dict[str, object] = {
        "schema_version": "0.1",
        "status": "running",
        "started_at_utc": datetime.now(UTC).isoformat(),
        "arguments": {"config": str(ws.config_path), "netlist": str(netlist), "cellmap": str(cellmap),
                      "library": plan["library"], "cell": cell, "view": plan["view"], "open_mode": open_mode,
                      "replace": str(replace), "run_dir": str(run_dir)},
    }
    write_json(record_path, record)
    try:
        session = connect_verified(ws.config, library_name=plan["library"])
        record["bridge"] = session.evidence
        result = generate_calibre_view(session.client, netlist=netlist, library=plan["library"], cell=cell,
                                       view=plan["view"], cellmap=cellmap, run_dir=run_dir,
                                       settings={"open_calibreview": open_mode}, replace=replace,
                                       check_and_save=check_and_save)
        record["calibre_view"] = result
        record["status"] = result["status"]
    except BaseException as error:
        _failed(record, record_path, error, run_dir)
    record["finished_at_utc"] = datetime.now(UTC).isoformat()
    write_json(record_path, record)
    return {"status": record["status"], "view": f"{plan['library']}/{cell}/{plan['view']}",
            "summary": record["calibre_view"]["summary"], "evidence": str(record_path)}


# ---- internals ---------------------------------------------------------------------------------


def _failed(record: dict[str, object], record_path: Path, error: BaseException, evidence: Path) -> None:
    """Keep the failed record (as the old scripts did), then report it."""
    record["status"] = "failed"
    record["error"] = f"{type(error).__name__}: {error}"
    record["finished_at_utc"] = datetime.now(UTC).isoformat()
    write_json(record_path, record)
    if not isinstance(error, Exception):
        raise error
    raise OperationFailed({"status": "failed", "stage": "command", "evidence": str(evidence),
                           "error": record["error"]}) from error
