"""Saved-Maestro operations: read back (L2), create, apply a design point, sync declared corners or the
switch view list, validate offline, run (L4), convert a history.

The single-step functions take a ProjectConfig and explicit identities. The chains (`read_and_run`,
`create`, `apply_point`, `convert_history`, `sync_corners`, `sync_switch_view_list`) take a Workspace,
which names every path.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil

from ..cadence.maestro_common import maestro_view_exists
from ..cadence.maestro_design_point import (
    READER_PSF_FILES,
    apply_design_point,
    check_design_point,
    convert_history_psf,
)
from ..cadence.maestro_multi_analysis import (
    apply_setup,
    declared_switch_view_list,
    extend_setup,
    load_manifest,
    sync_saved_analysis_options,
    sync_saved_corners,
    sync_saved_switch_view_list,
    sync_saved_variables,
)
from ..cadence.maestro_readback import build_readback_manifest, load_readback_manifest, read_saved_maestro_setup
from ..cadence.maestro_runner import run_saved_maestro
from ..cadence.view_delete import delete_view
from ..config import ProjectConfig
from ..run_workspace import initialize_evidence_directory, initialize_run
from ..session import connect_verified
from ..workspace.project import Workspace
from . import OperationFailed, error_record, write_json


DEFAULT_TIMEOUT_S = 600
CREATE_MODES = ("create", "extend_existing", "sync_analysis", "sync_variables")


# ---- single steps ------------------------------------------------------------------------------


def read_saved_setup(config: ProjectConfig, *, library: str, cell: str, view: str, run_id: str,
                     source_manifest: Path | None = None) -> dict[str, object]:
    """L2: capture one saved Maestro view into an immutable readback manifest (read-only)."""
    workspace = initialize_run(config, run_id=run_id)
    record_path = workspace.run_dir / "manifest.json"
    record: dict[str, object] = {
        "schema_version": "0.1", "status": "running", "stage": "connect_verified", "run_id": workspace.run_id,
        "maestro": {"library": library, "cell": cell, "view": view},
        "limitation": "Read-only saved-Maestro semantic capture; no setup or result state is changed.",
    }
    write_json(record_path, record)
    try:
        source = None
        if source_manifest is not None:
            input_dir = workspace.run_dir / "inputs"
            input_dir.mkdir()
            source = _snapshot(source_manifest, input_dir / "creation-maestro-manifest.json")
            record["source_manifest"] = source
        verified = connect_verified(config, library_name=library)
        record["bridge"] = verified.evidence
        if not maestro_view_exists(verified.client, library, cell, view=view):
            raise FileNotFoundError("saved Maestro view does not exist")
        record["stage"] = "read_saved_setup"
        session = verified.client.maestro.open_session(library, cell, view=view)
        try:
            setup = read_saved_maestro_setup(verified.client, library, cell, session=session, view=view)
        finally:
            verified.client.maestro.close_session(session)
        readback = build_readback_manifest(setup, bridge=verified.evidence, source_manifest=source)
        readback_path = workspace.run_dir / "readback-manifest.json"
        write_json(readback_path, readback)
        record.update(readback_manifest=str(readback_path), setup_sha256=readback["setup_sha256"],
                      execution_contract=readback["execution_contract"]["status"],
                      status="l2_maestro_readback_complete", stage="complete")
    except Exception as error:
        _fail(record, record_path, error, evidence=workspace.run_dir)
    write_json(record_path, record)
    return {"status": record["status"], "run_id": run_id, "evidence": str(workspace.run_dir),
            "readback_manifest": record["readback_manifest"], "setup_sha256": record["setup_sha256"]}


def run_saved_setup(config: ProjectConfig, *, library: str, cell: str, view: str, run_id: str,
                    timeout_s: int = DEFAULT_TIMEOUT_S, readback_manifest: Path | None = None) -> dict[str, object]:
    """L4: run every enabled test of the saved setup exactly as read; optionally recheck a readback first."""
    workspace = initialize_run(config, run_id=run_id)
    record_path = workspace.run_dir / "manifest.json"
    record: dict[str, object] = {
        "schema_version": "0.1", "status": "running", "stage": "connect_verified", "run_id": workspace.run_id,
        "maestro": {"library": library, "cell": cell, "view": view}, "scope": "all_enabled_tests",
        "timeout_seconds": timeout_s,
        "limitation": "Runs the saved setup exactly as read. It does not edit variables, analyses, outputs, or corners.",
    }
    write_json(record_path, record)
    try:
        session = connect_verified(config, library_name=library)
        record["bridge"] = session.evidence
        if not maestro_view_exists(session.client, library, cell, view=view):
            raise FileNotFoundError("saved Maestro view does not exist")
        readback = None
        if readback_manifest is not None:
            readback = load_readback_manifest(readback_manifest)
            if readback["maestro"] != record["maestro"]:
                raise ValueError("readback manifest Maestro identity does not match the requested view")
            record["readback_manifest"] = str(readback_manifest.resolve())
            record["readback_setup_sha256"] = readback["setup_sha256"]
        record["stage"] = "run_all_enabled_tests"
        record["execution"] = run_saved_maestro(session.client, library, cell, timeout=timeout_s,
                                                expected_readback=readback, view=view)
        record["status"] = "l4_completed" if record["execution"]["status"] == "completed" else "l4_partial_failure"
        record["stage"] = "complete"
    except Exception as error:
        _fail(record, record_path, error, evidence=workspace.run_dir)
    write_json(record_path, record)
    return {"status": record["status"], "run_id": run_id, "evidence": str(workspace.run_dir),
            "setup_sha256": record.get("readback_setup_sha256"), "executions": _executions(record)}


def apply_setup_manifest(config: ProjectConfig, manifest_path: Path, *, evidence_dir: Path,
                         mode: str = "create", sync_tests: list[str] | None = None) -> dict[str, object]:
    """L2: create one new manifest-owned Maestro view (or update it in one declared mode); no simulation."""
    if mode not in CREATE_MODES:
        raise ValueError(f"mode must be one of {CREATE_MODES}")
    if (mode == "sync_analysis") != bool(sync_tests):
        raise ValueError("sync_analysis needs the named tests, and only it takes them")
    manifest = load_manifest(manifest_path)
    evidence_dir = initialize_evidence_directory(evidence_dir)
    snapshot = evidence_dir / "inputs" / "maestro_manifest.json"
    snapshot.parent.mkdir()
    snapshot.write_bytes(manifest_path.read_bytes())
    record: dict[str, object] = {
        "schema_version": "0.1", "status": "running", "stage": "connect_verified", "evidence_dir": str(evidence_dir),
        "input_manifest": str(manifest_path.resolve()), "input_snapshot": str(snapshot),
        "manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(), "mode": mode,
        "limitation": "Maestro setup creation/readback only; no simulation is run.",
    }
    record_path = evidence_dir / "manifest.json"
    write_json(record_path, record)
    try:
        session = connect_verified(config, library_name=manifest["oa"]["library"])
        record["bridge"] = session.evidence
        maestro = manifest["maestro"]
        exists = maestro_view_exists(session.client, maestro["library"], maestro["cell"], view=maestro["view"])
        if exists and mode == "create":
            raise FileExistsError("manifest-owned Maestro view already exists")
        if not exists and mode != "create":
            raise FileNotFoundError("cannot update a Maestro view that does not exist")
        record["stage"] = "apply_setup"
        if mode == "extend_existing":
            record["setup_readback"] = extend_setup(session.client, manifest)
        elif mode == "sync_analysis":
            record["setup_readback"] = {"mode": "synced_saved_analysis_options",
                                        "tests": sync_saved_analysis_options(session.client, manifest, sync_tests)}
        elif mode == "sync_variables":
            record["setup_readback"] = {"mode": "synced_saved_variables",
                                        "variables": sync_saved_variables(session.client, manifest)}
        else:
            record["setup_readback"] = apply_setup(session.client, manifest)
        record["status"] = "l2_maestro_setup_verified"
        record["stage"] = "complete"
    except Exception as error:
        _fail(record, record_path, error, evidence=evidence_dir)
    write_json(record_path, record)
    return {"status": record["status"], "evidence": str(evidence_dir)}


def delete_saved_view(config: ProjectConfig, *, library: str, cell: str, view: str, evidence_dir: Path) -> dict[str, object]:
    """Irreversible OA delete of one view, with its own evidence record."""
    Workspace.fresh(evidence_dir).mkdir(parents=True)
    record_path = evidence_dir / "manifest.json"
    record: dict[str, object] = {"status": "running", "operation": "delete_oa_view",
                                 "target": {"library": library, "cell": cell, "view": view}}
    write_json(record_path, record)
    try:
        session = connect_verified(config, library_name=library)
        record["bridge"] = session.evidence
        record["stage"] = "delete"
        record.update(delete_view(session.client, library, cell, view))
    except Exception as error:
        _fail(record, record_path, error, evidence=evidence_dir)
    write_json(record_path, record)
    return {"status": "deleted", "evidence": str(evidence_dir)}


# ---- chains on a workspace ---------------------------------------------------------------------


def plan_read_and_run(ws: Workspace, cell: str, manifest_file: str | None = None) -> dict[str, object]:
    source = ws.design_file(cell, manifest_file, default_key="maestro_manifest", must_exist=manifest_file is not None)
    view = _manifest_view(source) if source.is_file() else "maestro"
    utc = ws.utc()
    return {
        "cell": cell, "view": view, "source_manifest": str(source) if source.is_file() else None,
        "l2_run_id": ws.run_id(cell, "l2", view=view, utc=utc),
        "l4_run_id": ws.run_id(cell, "l4", view=view, utc=utc),
        "readback_copy": str(ws.path("maestro_readback", cell=cell, view=view, utc=utc)),
        "steps": ["l2_readback", "copy_readback_to_design_evidence", "l4_run_checked_against_readback"],
    }


def read_and_run(ws: Workspace, cell: str, manifest_file: str | None = None,
                 timeout_s: int = DEFAULT_TIMEOUT_S) -> dict[str, object]:
    """Fresh L2 readback, kept in the design's evidence, then an L4 run that must still match it."""
    plan = plan_read_and_run(ws, cell, manifest_file)
    view, readback_copy = plan["view"], Workspace.fresh(Path(plan["readback_copy"]))
    library = ws.config.library.name
    source = Path(plan["source_manifest"]) if plan["source_manifest"] else None
    stage = "l2_readback"
    try:
        l2 = read_saved_setup(ws.config, library=library, cell=cell, view=view, run_id=plan["l2_run_id"],
                              source_manifest=source)
        readback_copy.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(l2["readback_manifest"], readback_copy)
        stage = "l4_run"
        l4 = run_saved_setup(ws.config, library=library, cell=cell, view=view, run_id=plan["l4_run_id"],
                             timeout_s=timeout_s, readback_manifest=readback_copy)
    except OperationFailed as failure:
        raise OperationFailed({**failure.summary, "stage": stage, "cell": cell,
                               "l2_run_id": plan["l2_run_id"], "l4_run_id": plan["l4_run_id"]}) from failure
    return {"status": l4["status"], "cell": cell, "view": view, "l2_run_id": plan["l2_run_id"],
            "l4_run_id": plan["l4_run_id"], "readback_manifest": str(readback_copy),
            "setup_sha256": l4["setup_sha256"], "evidence": l4["evidence"], "executions": l4["executions"]}


def plan_create(ws: Workspace, cell: str, manifest_file: str | None = None, *, overwrite: bool = False) -> dict[str, object]:
    manifest_path = ws.design_file(cell, manifest_file, default_key="maestro_manifest")
    manifest = load_manifest(manifest_path)
    _require_target(ws, cell, manifest)
    view = ws.view(manifest["maestro"]["view"])
    stem = manifest_path.stem
    plan: dict[str, object] = {"cell": cell, "view": view, "manifest": str(manifest_path), "overwrite": overwrite}
    if not overwrite:
        first = ws.path("maestro_create_evidence", cell=cell, stem=stem)
        plan["evidence"] = str(Workspace.next_attempt(first, lambda n: first.with_name(f"{first.name}-attempt-{n:03d}")))
        plan["steps"] = ["create_view"]
        return plan
    sha16 = hashlib.sha256(manifest_path.read_bytes()).hexdigest()[:16]
    attempt = 1
    while (root := ws.path("maestro_overwrite_evidence", cell=cell, view=view, stem=stem,
                           manifest_sha16=sha16, attempt=attempt)).exists():
        attempt += 1
    names = {phase: ws.text("maestro_overwrite_run_id", cell=cell, view=view, phase=phase,
                            manifest_sha16=sha16, attempt=attempt) for phase in ("pre", "post")}
    plan.update(evidence=str(root), pre_run_id=names["pre"], post_run_id=names["post"],
                steps=["l2_readback_before", "delete_view", "create_view", "l2_readback_after"])
    return plan


def create(ws: Workspace, cell: str, manifest_file: str | None = None, *, overwrite: bool = False,
           mode: str = "create", sync_tests: list[str] | None = None) -> dict[str, object]:
    """Create the view; with overwrite, read it back, delete it, create it and read it back again."""
    if overwrite and mode != "create":
        raise ValueError("--overwrite replaces the whole view; it does not combine with an update mode")
    plan = plan_create(ws, cell, manifest_file, overwrite=overwrite)
    manifest_path, view, library = Path(plan["manifest"]), plan["view"], ws.config.library.name
    evidence = Path(plan["evidence"])
    if not overwrite:
        result = apply_setup_manifest(ws.config, manifest_path, evidence_dir=evidence, mode=mode, sync_tests=sync_tests)
        return {**result, "cell": cell, "view": view, "mode": mode}
    evidence.mkdir(parents=True)
    steps: dict[str, object] = {}
    steps["l2_readback_before"] = read_saved_setup(ws.config, library=library, cell=cell, view=view,
                                                   run_id=plan["pre_run_id"], source_manifest=manifest_path)
    steps["delete_view"] = delete_saved_view(ws.config, library=library, cell=cell, view=view,
                                             evidence_dir=evidence / "delete")
    steps["create_view"] = apply_setup_manifest(ws.config, manifest_path, evidence_dir=evidence / "apply")
    steps["l2_readback_after"] = read_saved_setup(ws.config, library=library, cell=cell, view=view,
                                                  run_id=plan["post_run_id"], source_manifest=manifest_path)
    return {"status": "maestro_overwrite_completed", "cell": cell, "view": view, "evidence": str(evidence),
            "steps": steps}


def plan_apply_point(ws: Workspace, cell: str, source_deck: Path, manifest_file: str | None = None, *,
                     run: bool = False) -> dict[str, object]:
    manifest_path = ws.design_file(cell, manifest_file, default_key="maestro_manifest")
    manifest = load_manifest(manifest_path)
    _require_target(ws, cell, manifest)
    if not source_deck.is_file():
        raise FileNotFoundError(f"source deck does not exist: {source_deck}")
    view = ws.view(manifest["maestro"].get("view", "maestro"))
    run_id = ws.run_id(cell, "design-point", view=view)
    plan: dict[str, object] = {"cell": cell, "view": view, "manifest": str(manifest_path), "source_deck": str(source_deck),
                               "run_id": run_id, "deck_check": check_design_point(manifest, source_deck),
                               "steps": ["apply_variables", "l2_verify"] + (["l4_run", "psf_ascii_copy"] if run else [])}
    if run:
        plan["psf_bin"] = str(_psf_bin(ws))
        plan["psf_ascii"] = str(ws.config.raw_run_root / f"{run_id}-psfascii")
    return plan


def apply_point(ws: Workspace, cell: str, source_deck: Path, manifest_file: str | None = None, *, run: bool = False,
                close_background: bool = False, keep_open: bool = False,
                timeout_s: int = DEFAULT_TIMEOUT_S) -> dict[str, object]:
    """Apply a design point's variables in place (no delete), verify (L2), optionally run (L4) + PSF-ASCII copy."""
    if keep_open and not run:
        raise ValueError("--keep-open requires --run")
    plan = plan_apply_point(ws, cell, source_deck, manifest_file, run=run)
    manifest_path = Path(plan["manifest"])
    manifest = load_manifest(manifest_path)
    maestro = manifest["maestro"]
    config = ws.config
    workspace = initialize_run(config, run_id=plan["run_id"])
    run_dir = workspace.run_dir
    snapshot = run_dir / "inputs" / "maestro_manifest.json"
    snapshot.parent.mkdir()
    snapshot.write_bytes(manifest_path.read_bytes())
    record: dict[str, object] = {
        "schema_version": "0.1", "status": "running", "stage": "connect_verified", "run_id": workspace.run_id,
        "operation": "apply_design_point", "target": maestro, "input_manifest": str(manifest_path.resolve()),
        "input_snapshot": str(snapshot), "manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
        "design_point": manifest.get("provenance", {}).get("design_point"),
        "limitation": "variable values only; analyses, outputs, tests and topology come from the saved setup",
    }
    record_path = run_dir / "manifest.json"
    write_json(record_path, record)
    try:
        session = connect_verified(config, library_name=manifest["oa"]["library"])
        record["bridge"] = session.evidence
        view = plan["view"]
        if not maestro_view_exists(session.client, maestro["library"], maestro["cell"], view=view):
            raise FileNotFoundError("a design point is applied to an existing Maestro view; create it first")
        record["stage"] = "apply"
        record["apply"] = apply_design_point(session.client, manifest, source_deck=source_deck,
                                             close_background=close_background)
        record["status"] = "l2_design_point_verified"
        if run:
            record["stage"] = "run"
            execution = run_saved_maestro(session.client, maestro["library"], maestro["cell"], timeout=timeout_s,
                                          view=view, close_opened_session=not keep_open)
            record["execution"] = execution
            record["status"] = "l4_completed" if execution["status"] == "completed" else "l4_partial_failure"
            record["stage"] = "psf_ascii"
            first = next(iter(execution["executions"].values()))
            record["psf_ascii"] = convert_history_psf(first["results"]["results_dir"], first["history"],
                                                      list(execution["executions"]), Path(plan["psf_ascii"]),
                                                      Path(plan["psf_bin"]))
        record["stage"] = "complete"
    except Exception as error:
        _fail(record, record_path, error, evidence=run_dir)
    write_json(record_path, record)
    return {"status": record["status"], "cell": cell, "run_id": plan["run_id"], "evidence": str(run_dir),
            "executions": _executions(record)}


def plan_convert_history(ws: Workspace, cell: str, history: str, *, view: str = "maestro",
                         all_files: bool = False, tests: list[str] | None = None) -> dict[str, object]:
    history = ws.name(history, "history")
    if history.lower().startswith("latest"):
        raise ValueError('history must be one explicit name (e.g. Interactive.0), never "latest"')
    if ws.config.maestro is None:
        raise ValueError("project.toml has no [maestro] section with results_root")
    library = ws.config.library.name
    history_dir = ws.config.maestro.results_root / library / ws.name(cell) / ws.view(view) / "results" / "maestro" / history
    if not history_dir.is_dir():
        raise FileNotFoundError(f"Maestro history does not exist: {history_dir}")
    points = sorted((p for p in history_dir.iterdir() if p.is_dir() and p.name.isdigit()), key=lambda p: int(p.name))
    if not points:
        raise FileNotFoundError(f"{history_dir} has no point folders")
    suffix = "psf-ascii-all" if all_files else "psf-ascii"
    out_root = ws.config.run_root / ws.run_id(cell, f"{history}-{suffix}", view=view)
    return {"cell": cell, "view": view, "history": str(history_dir), "out_root": str(Workspace.fresh(out_root)),
            "psf_bin": str(_psf_bin(ws)), "first_point": str(points[0]),
            "tests": tests or sorted(p.name for p in points[0].iterdir() if (p / "psf").is_dir()),
            "only": "all" if all_files else sorted(READER_PSF_FILES)}


def convert_history(ws: Workspace, cell: str, history: str, *, view: str = "maestro", all_files: bool = False,
                    tests: list[str] | None = None) -> dict[str, object]:
    """Copy one explicit history's PSF to PSF-ASCII (reader files only unless all_files). No Virtuoso session."""
    plan = plan_convert_history(ws, cell, history, view=view, all_files=all_files, tests=tests)
    out_root = Path(plan["out_root"])
    record = convert_history_psf(plan["first_point"], Path(plan["history"]).name, plan["tests"], out_root,
                                 Path(plan["psf_bin"]), None if all_files else READER_PSF_FILES)
    (out_root / "conversion.json").write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    converted = record.get("points") or {"1": record.get("tests", {})}
    files = sum(len(t["files_sha256"]) for p in converted.values() for t in p.values())
    return {"status": "converted", "cell": cell, "out_root": str(out_root), "history": plan["history"],
            "points": len(converted), "tests": plan["tests"], "files": files, "only": record["only"]}


# ---- validate, and sync a saved view's declared corners / switch view list ---------------------


def validate(ws: Workspace, cell: str, manifest_file: str | None = None) -> dict[str, object]:
    """Offline: one supported multi-analysis Maestro manifest, no Bridge access."""
    path = ws.design_file(cell, manifest_file, default_key="maestro_manifest")
    manifest = load_manifest(path)
    return {"status": "validated", "manifest": str(path.resolve()),
            "manifest_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "tests": [test["name"] for test in manifest["tests"]]}


def plan_sync_corners(ws: Workspace, cell: str, manifest_file: str | None = None) -> dict[str, object]:
    manifest_path = ws.design_file(cell, manifest_file, default_key="maestro_manifest")
    manifest = load_manifest(manifest_path)
    _require_target(ws, cell, manifest)
    declared = manifest.get("corners")
    if not declared:
        raise ValueError("manifest declares no corners")
    view = ws.view(manifest["maestro"].get("view", "maestro"))
    utc = ws.utc()
    return {"cell": cell, "view": view, "manifest": str(manifest_path), "maestro": manifest["maestro"],
            "corners": declared, "tests": [test["name"] for test in manifest["tests"]],
            "pre_run_id": ws.run_id(cell, "pre-corners", view=view, utc=utc),
            "run_id": ws.run_id(cell, "corners", view=view, utc=utc),
            "post_run_id": ws.run_id(cell, "post-corners", view=view, utc=utc),
            "steps": ["l2_readback_before", "sync_corners", "l2_readback_after"]}


def sync_corners(ws: Workspace, cell: str, manifest_file: str | None = None) -> dict[str, object]:
    """L2 readback, create/update the declared corners in place, L2 readback again; one shared UTC."""
    plan = plan_sync_corners(ws, cell, manifest_file)
    manifest_path, view, library = Path(plan["manifest"]), plan["view"], ws.config.library.name
    steps: dict[str, object] = {}
    stage = "l2_readback_before"
    try:
        steps[stage] = read_saved_setup(ws.config, library=library, cell=cell, view=view,
                                        run_id=plan["pre_run_id"], source_manifest=manifest_path)
        stage = "sync_corners"
        steps[stage] = sync_saved_corners_manifest(ws.config, manifest_path, run_id=plan["run_id"])
        stage = "l2_readback_after"
        steps[stage] = read_saved_setup(ws.config, library=library, cell=cell, view=view,
                                        run_id=plan["post_run_id"], source_manifest=manifest_path)
    except OperationFailed as failure:
        raise OperationFailed({**failure.summary, "stage": stage, "cell": cell, "steps": steps}) from failure
    return {"status": steps["sync_corners"]["status"], "cell": cell, "view": view, "steps": steps}


def plan_sync_switch_view_list(ws: Workspace, cell: str, manifest_file: str | None = None) -> dict[str, object]:
    manifest_path = ws.design_file(cell, manifest_file, default_key="maestro_manifest")
    manifest = load_manifest(manifest_path)
    _require_target(ws, cell, manifest)
    declared = declared_switch_view_list(manifest)
    if declared is None:
        raise ValueError("manifest declares no switch_view_list")
    view = ws.view(manifest["maestro"].get("view", "maestro"))
    return {"cell": cell, "view": view, "manifest": str(manifest_path), "maestro": manifest["maestro"],
            "switch_view_list": declared, "tests": [test["name"] for test in manifest["tests"]],
            "run_id": ws.run_id(cell, "switch-view-list", view=view), "steps": ["sync_switch_view_list"]}


def sync_switch_view_list(ws: Workspace, cell: str, manifest_file: str | None = None) -> dict[str, object]:
    """Set the manifest's switch view list on every test of the saved view; each write is read back."""
    plan = plan_sync_switch_view_list(ws, cell, manifest_file)
    result = sync_saved_switch_view_list_manifest(ws.config, Path(plan["manifest"]), run_id=plan["run_id"])
    return {**result, "cell": cell, "view": plan["view"]}


def sync_saved_corners_manifest(config: ProjectConfig, manifest_path: Path, *, run_id: str) -> dict[str, object]:
    """L2: create or update only the manifest-declared corners of the existing saved view, and verify them."""
    manifest = load_manifest(manifest_path)
    declared = manifest.get("corners")
    if not declared:
        raise ValueError("manifest declares no corners")
    limitation = ("Creates or updates only the declared corners (temperature list and model-section "
                  "overrides) of the existing view. It does not modify schematic, tests, analyses, "
                  "variables or outputs, does not remove corners, and does not run simulation.")
    return _sync_saved(config, manifest_path, manifest, run_id=run_id, key="corners", declared=declared,
                       stage="sync_corners", status="l2_maestro_corners_synchronized",
                       limitation=limitation, apply=sync_saved_corners)


def sync_saved_switch_view_list_manifest(config: ProjectConfig, manifest_path: Path, *, run_id: str) -> dict[str, object]:
    """L2: set only the manifest-declared switch view list on every test of the existing saved view."""
    manifest = load_manifest(manifest_path)
    declared = declared_switch_view_list(manifest)
    if declared is None:
        raise ValueError("manifest declares no switch_view_list")
    limitation = ("Sets only the switch view list, on every test of the declared view. It does "
                  "not modify schematic, analyses, variables, outputs, corners, or run simulation.")
    return _sync_saved(config, manifest_path, manifest, run_id=run_id, key="switch_view_list", declared=declared,
                       stage="sync_switch_view_list", status="l2_maestro_switch_view_list_synchronized",
                       limitation=limitation, apply=sync_saved_switch_view_list)


def _sync_saved(config: ProjectConfig, manifest_path: Path, manifest: dict, *, run_id: str, key: str, declared: object,
                stage: str, status: str, limitation: str, apply) -> dict[str, object]:
    workspace = initialize_run(config, run_id=run_id)
    snapshot = workspace.run_dir / "inputs" / "maestro_manifest.json"
    snapshot.parent.mkdir()
    snapshot.write_bytes(manifest_path.read_bytes())
    record_path = workspace.run_dir / "manifest.json"
    record: dict[str, object] = {
        "schema_version": "0.1", "status": "running", "stage": "connect_verified", "run_id": workspace.run_id,
        "input_manifest": str(manifest_path.resolve()), "input_snapshot": str(snapshot),
        "manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
        "maestro": manifest["maestro"], key: declared, "limitation": limitation,
    }
    write_json(record_path, record)
    try:
        session = connect_verified(config, library_name=manifest["oa"]["library"])
        record["bridge"] = session.evidence
        maestro = manifest["maestro"]
        if not maestro_view_exists(session.client, maestro["library"], maestro["cell"], view=maestro.get("view", "maestro")):
            raise FileNotFoundError("manifest-owned Maestro view does not exist")
        record["stage"] = stage
        record["applied"] = apply(session.client, manifest)
        record["status"] = status
        record["stage"] = "complete"
    except Exception as error:
        _fail(record, record_path, error, evidence=workspace.run_dir)
    write_json(record_path, record)
    return {"status": record["status"], "run_id": run_id, "evidence": str(workspace.run_dir),
            "applied": record["applied"]}


# ---- helpers -----------------------------------------------------------------------------------


def _snapshot(path: Path, snapshot: Path) -> dict[str, str]:
    if not path.is_file():
        raise FileNotFoundError("creation manifest does not exist: {}".format(path))
    snapshot.write_bytes(path.read_bytes())
    return {"path": str(path.resolve()), "snapshot": str(snapshot), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def _fail(record: dict[str, object], record_path: Path, error: Exception, *, evidence: Path) -> None:
    stage = record.get("stage")
    record["status"] = "failed"
    record["error"] = error_record(error)
    write_json(record_path, record)
    raise OperationFailed({"status": "failed", "stage": stage, "evidence": str(evidence), "error": str(error)}) from error


def _executions(record: dict[str, object]) -> dict[str, object] | None:
    execution = record.get("execution")
    executions = execution.get("executions") if isinstance(execution, dict) else None
    if not isinstance(executions, dict):
        return None
    return {test: {"history": item.get("history"), "status": item.get("status"),
                   "results_dir": (item.get("results") or {}).get("results_dir")}
            for test, item in executions.items() if isinstance(item, dict)}


def _manifest_view(path: Path) -> str:
    view = json.loads(path.read_text(encoding="utf-8")).get("maestro", {}).get("view")
    return Workspace.view(view)


def _require_target(ws: Workspace, cell: str, manifest: dict) -> None:
    for identity in ("oa", "maestro"):
        for key, expected in (("library", ws.config.library.name), ("cell", cell)):
            observed = manifest[identity][key]
            if observed != expected:
                raise ValueError(f"manifest {identity}.{key} must be {expected!r}, observed {observed!r}")


def _psf_bin(ws: Workspace) -> Path:
    psf_bin = ws.config.maestro.psf_bin if ws.config.maestro else None
    if psf_bin is None:
        raise ValueError("project.toml [maestro] psf_bin is not set")
    return psf_bin
