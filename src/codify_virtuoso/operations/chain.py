"""Evaluate one committed vdraw layout: build it in OA, sign it off, extract it — one folder per layout commit.

Stages run serially and the first failure stops the chain (its folder and record are kept):

    build    vdraw build plan -> OA layout view (replaced in place; the pre-change readback is kept);
             the saved readback must equal the plan
    signoff  Calibre DRC + LVS of the built view, in batch; DRC clean and LVS CORRECT required
    emx      pin-aware GDS of the built view, the cell's EMX settings + that GDS, one EMX solve
             (slow; not in the default stages, run only when named)

Folder: <runs>/chain/CELL/<commit12>/ (commit = the last commit of the layout data file, which must be tracked and
unmodified). chain.json there names the commit, every input hash, each stage's status and outputs; a copy goes to
designs/CELL/chain/<commit12>.json. No analysis: the Touchstone is read with codify_virtuoso.analysis.
"""

from __future__ import annotations

from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tomllib

from ..cadence.cellview import _evaluate
from ..cadence.emx_run import check_input, execute_emx
from ..cadence.signoff import check_manifest, check_passed, run_drc_lvs_check
from ..session import connect_verified
from ..workspace.project import Workspace
from . import OperationFailed, write_json
from . import emx as emx_ops
from .signoff import default_cds_lib


STAGES = ("build", "signoff", "emx")
DEFAULT_STAGES = ("build", "signoff")  # EMX is slow: it runs only when named in --stages
EMX_KEYS = {"ports", "sweep_Hz", "solver_options"}
CODIFY_ROOT = Path(__file__).resolve().parents[3]


def import_vdraw(ws: Workspace):
    """virtuoso_draw, installed or from the workspace's [layout] vdraw_source folder."""
    try:
        import virtuoso_draw
    except ModuleNotFoundError:
        source = ws.layout.get("vdraw_source")
        if not source:
            raise ModuleNotFoundError("virtuoso_draw is not importable; set [layout] vdraw_source to its source folder")
        sys.path.insert(0, source)
        import virtuoso_draw
    return virtuoso_draw


# ---- identities --------------------------------------------------------------------------------


def _git(root: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    if done.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed in {root}: {done.stderr.strip()}")
    return done.stdout.strip()


def data_identity(path: Path) -> dict[str, object]:
    """The layout data's git identity; refuses data that is untracked or modified (a round is a commit)."""
    path = path.resolve()
    top = Path(_git(path.parent, "rev-parse", "--show-toplevel"))
    relative = str(path.relative_to(top))
    if subprocess.run(["git", "-C", str(top), "ls-files", "--error-unmatch", relative], capture_output=True).returncode:
        raise ValueError(f"layout data is not tracked by git; commit it first: {relative}")
    if _git(top, "status", "--porcelain", "--", relative):
        raise ValueError(f"layout data has uncommitted changes; commit them first: {relative}")
    commit = _git(top, "log", "-1", "--format=%H", "--", relative)
    return {"repository": str(top), "path": relative, "commit": commit, "commit12": commit[:12],
            "head": _git(top, "rev-parse", "HEAD"), "blob": _git(top, "rev-parse", f"{commit}:{relative}"),
            "sha256": _sha256(path)}


def tool_identity(root: Path) -> dict[str, object]:
    try:
        return {"root": str(root), "commit": _git(root, "rev-parse", "HEAD"),
                "modified": bool(_git(root, "status", "--porcelain", "--untracked-files=no"))}
    except RuntimeError as error:
        return {"root": str(root), "error": str(error)}


def vdraw_context(ws: Workspace) -> dict[str, object]:
    """The vdraw project the layout data belongs to: its library, grid and technology cache."""
    import_vdraw(ws)
    from virtuoso_draw import layout as lay

    project = Path(ws.layout["vdraw_project"].format(workspace_root=ws.root))
    if not project.is_file():
        raise FileNotFoundError(f"no vdraw project file: {project} (set [layout] vdraw_project)")
    data = tomllib.loads(project.read_text(encoding="utf-8"))
    library = data["project"]["library"]
    if library != ws.config.library.name:
        raise ValueError(f"vdraw project library {library} is not the workspace library {ws.config.library.name}")
    grid = data.get("layout", {}).get("grid")
    if grid is None:
        raise ValueError(f"{project} has no [layout] grid")
    symbols = Path(data["project"].get("symbols", "symbols"))
    tech_path = (symbols if symbols.is_absolute() else project.parent / symbols) / "_layout" / "tech.json"
    tech = lay.load_tech(tech_path)
    if tech is None:
        raise FileNotFoundError(f"no vdraw technology cache: {tech_path} (vdraw layout setup)")
    import virtuoso_draw

    return {"project": str(project), "library": library, "grid": float(grid), "tech_path": str(tech_path),
            "tech_sha256": _sha256(tech_path), "tech": tech, "root": Path(virtuoso_draw.__file__).resolve().parents[1]}


def emx_settings(ws: Workspace, path: Path) -> dict[str, object]:
    """The cell's EMX settings without the GDS, completed from [emx]: solver, process file, key."""
    settings = json.loads(path.read_text())
    unknown, missing = set(settings) - EMX_KEYS, EMX_KEYS - set(settings)
    if unknown or missing:
        raise ValueError(f"{path}: EMX settings take exactly {sorted(EMX_KEYS)}; unknown {sorted(unknown)}, missing {sorted(missing)}")
    emx = ws.config.emx
    if emx is None:
        raise ValueError(f"project config has no [emx] section: {ws.config_path}")
    options = list(settings["solver_options"])
    options += [token for token in emx.user_parameters.split() if token not in options]
    return {"executable": str(emx.home / "bin" / "emx"), "process_file": str(emx.process_path / emx.process_name),
            "ports": settings["ports"], "sweep_Hz": settings["sweep_Hz"], "solver_options": options}


# ---- plan --------------------------------------------------------------------------------------


def plan_chain(ws: Workspace, cell: str, *, data: str | None = None, view: str | None = None,
               schematic_view: str | None = None, stages: list[str] | None = None, emx: str | None = None,
               signoff: str | None = None, replace: bool = False) -> dict[str, object]:
    import_vdraw(ws)
    from virtuoso_draw import layout as lay

    cell = ws.name(cell)
    stages = list(stages or DEFAULT_STAGES)
    if tuple(stages) != STAGES[:len(stages)]:
        raise ValueError(f"stages run in order from build: one of {[list(STAGES[:n]) for n in range(1, len(STAGES) + 1)]}")
    data_path = ws.design_file(cell, data, default_key="layout_data")
    identity = data_identity(data_path)
    vd = vdraw_context(ws)
    build = lay.build_plan(lay.load(data_path), vd["library"], cell, vd["grid"], vd["tech"])
    build["view"] = ws.view(view or build["view"])
    plan: dict[str, object] = {"cell": cell, "library": ws.config.library.name, "view": build["view"], "stages": stages,
                               "data": identity, "vdraw": {k: v for k, v in vd.items() if k not in ("tech", "root")},
                               "build_plan_sha256": hashlib.sha256(json.dumps(build, sort_keys=True).encode()).hexdigest()}

    if "signoff" in stages:
        if not schematic_view:
            raise ValueError("the signoff stage needs --schematic-view (the LVS reference)")
        manifest_path = ws.design_file(cell, signoff, default_key="signoff_check_manifest")
        check_manifest(json.loads(manifest_path.read_text()), run_id=f"{cell}-{identity['commit12']}",
                       stages=["drc", "lvs"], oa_overrides={"library": ws.config.library.name, "cell": cell,
                                                            "layout_view": build["view"],
                                                            "schematic_view": ws.view(schematic_view)})
        plan["schematic_view"] = schematic_view
        plan["signoff_manifest"] = {"path": str(manifest_path), "sha256": _sha256(manifest_path)}
        if not default_cds_lib(ws).is_file():
            raise FileNotFoundError(f"cds.lib is absent: {default_cds_lib(ws)}")
    if "emx" in stages:
        emx_path = ws.design_file(cell, emx, default_key="emx_settings")
        emx_settings(ws, emx_path)
        emx_ops.require_stream_files(ws)
        plan["emx_settings"] = {"path": str(emx_path), "sha256": _sha256(emx_path)}

    fields = {"run_root": ws.config.run_root, "workspace_root": ws.root, "commit12": identity["commit12"]}
    folder = ws.path("chain_dir", cell=cell, **fields)
    record = ws.path("chain_record", cell=cell, **fields)
    existing = [str(p) for p in (folder, record) if p.exists()]
    if existing and not replace:
        raise FileExistsError(f"this layout commit was evaluated already (pass --replace to supersede it): {existing}")
    plan.update(folder=str(folder), record=str(record), supersedes=existing)
    return plan


# ---- run ---------------------------------------------------------------------------------------


def run_chain(ws: Workspace, cell: str, **options) -> dict[str, object]:
    import_vdraw(ws)
    from virtuoso_draw import layout as lay
    from virtuoso_draw.backends.bridge_worker import op_build_layout, read_layout

    plan = plan_chain(ws, cell, **options)
    cell, view, stages = plan["cell"], plan["view"], plan["stages"]
    folder, record_copy = Path(plan["folder"]), Path(plan["record"])
    superseded = _supersede([folder, record_copy]) if plan["supersedes"] else {}
    vd = vdraw_context(ws)
    build = lay.build_plan(lay.load(Path(plan["data"]["repository"]) / plan["data"]["path"]),
                           vd["library"], cell, vd["grid"], vd["tech"])
    build["view"] = view

    folder.mkdir(parents=True)
    record: dict[str, object] = {
        "schema_version": "0.1", "kind": "layout_chain", "status": "running",
        "started_at_utc": datetime.now(UTC).isoformat(), "oa": {"library": plan["library"], "cell": cell, "view": view},
        "data": plan["data"], "build_plan_sha256": plan["build_plan_sha256"], "vdraw": plan["vdraw"],
        "signoff_manifest": plan.get("signoff_manifest"), "emx_settings": plan.get("emx_settings"),
        "schematic_view": plan.get("schematic_view"), "config_sha256": _sha256(ws.config_path),
        "tools": {"codify": tool_identity(CODIFY_ROOT), "vdraw": tool_identity(vd["root"])},
        "superseded": superseded, "stages": {name: {"status": "pending"} for name in stages},
    }
    record_path = folder / "chain.json"

    def save() -> None:
        write_json(record_path, record)
        record_copy.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(record_path, record_copy)

    def stage(name: str, **fields) -> dict:
        entry = record["stages"][name]
        entry.update(fields)
        save()
        return entry

    save()
    current = "preflight"
    try:
        session = connect_verified(ws.config)
        record["bridge"] = session.evidence
        client = session.client

        current = "build"
        stage("build", status="running", started_at_utc=datetime.now(UTC).isoformat(), folder=str(folder / "build"))
        plan_path = folder / "build-plan.json"
        plan_path.write_text(json.dumps(build, indent=1) + "\n")
        exists = _evaluate(client, f'if(ddGetObj("{plan["library"]}" "{cell}" "{view}") t nil)', "view lookup", 30)
        if exists:
            write_json(folder / "pre-change-readback.json", read_layout(client, plan["library"], cell, view))
        built = op_build_layout(client, str(plan_path), str(folder / "build"), replace=bool(exists))
        if built.get("status") != "built":
            raise RuntimeError(f"OA build failed: {built.get('error')}")
        differences = lay.compare(build, json.loads(Path(built["readback"]).read_text()), vd["tech"])
        stage("build", replaced=bool(exists), readback=built["readback"], differences=differences,
                      finished_at_utc=datetime.now(UTC).isoformat(),
                      status="verified" if not differences else "mismatch")
        if differences:
            return _stop(record, save, record_path, "build", f"saved readback differs from the plan: {differences[:5]}")

        if "signoff" in stages:
            current = "signoff"
            stage("signoff", status="running", started_at_utc=datetime.now(UTC).isoformat(), folder=str(folder / "signoff"))
            manifest = check_manifest(json.loads(Path(plan["signoff_manifest"]["path"]).read_text()),
                                      run_id=f"{cell}-{plan['data']['commit12']}", stages=["drc", "lvs"],
                                      oa_overrides={"library": plan["library"], "cell": cell, "layout_view": view,
                                                    "schematic_view": plan["schematic_view"]})
            (folder / "signoff").mkdir()
            write_json(folder / "signoff" / "effective_manifest.json", manifest)
            result = run_drc_lvs_check(manifest=manifest, run_dir=folder / "signoff", cds_lib=default_cds_lib(ws))
            passed = check_passed(result["checks"])
            write_json(folder / "signoff" / "summary.json", {"passed": passed, **result["checks"]})
            stage("signoff", status="passed" if passed else "not_passed", finished_at_utc=datetime.now(UTC).isoformat(),
                  drc=result["checks"].get("drc", {}).get("verdict"), lvs=result["checks"].get("lvs", {}).get("verdict"))
            if not passed:
                return _stop(record, save, record_path, "signoff", f"DRC/LVS not passed: {folder / 'signoff' / 'summary.json'}")

        if "emx" in stages:
            current = "emx"
            stage("emx", status="running", started_at_utc=datetime.now(UTC).isoformat(), folder=str(folder / "emx"))
            gds = emx_ops.gds(ws, cell, layout_view=view, run_dir=folder / "emx-gds")
            spec = {"schema": "codify-emx-run/1", "oa_identity": [plan["library"], cell, view],
                    **emx_settings(ws, Path(plan["emx_settings"]["path"])),
                    "cadence_cshrc": str(emx_ops.cadence_cshrc(ws)), "gds_file": gds["gds"],
                    "gds_sha256": gds["gds_sha256"], "gds_cell": cell, "raw_run": str(folder / "emx")}
            input_path = folder / "emx-gds" / "emx_input.json"
            input_path.write_text(json.dumps(spec, indent=1) + "\n")
            check_input(spec)
            solved = execute_emx(input_path)
            touchstone = sorted(solved.get("outputs", []))
            stage("emx", status=solved["status"], finished_at_utc=datetime.now(UTC).isoformat(), gds=gds["gds"],
                  gds_sha256=gds["gds_sha256"], input=str(input_path), input_sha256=_sha256(input_path),
                  touchstone=touchstone)
            record["touchstone"] = touchstone
            if solved["status"] != "completed":
                return _stop(record, save, record_path, "emx", f"EMX did not complete: {folder / 'emx' / 'solver.log'}")
    except BaseException as error:
        if current in record["stages"]:
            record["stages"][current]["status"] = "failed"
        record.update(status="failed", failed_stage=current, error=f"{type(error).__name__}: {error}",
                      finished_at_utc=datetime.now(UTC).isoformat())
        save()
        if not isinstance(error, Exception):
            raise
        raise OperationFailed({"status": "failed", "stage": current, "record": str(record_path),
                               "error": record["error"]}) from error

    record.update(status="completed", finished_at_utc=datetime.now(UTC).isoformat())
    save()
    return _summary(record, record_path)


def _stop(record: dict, save, record_path: Path, name: str, reason: str) -> dict[str, object]:
    record.update(status="stopped", failed_stage=name, error=reason, finished_at_utc=datetime.now(UTC).isoformat())
    save()
    return _summary(record, record_path)


def _summary(record: dict, record_path: Path) -> dict[str, object]:
    return {"status": record["status"], "commit": record["data"]["commit"], "view": record["oa"]["view"],
            "stages": {name: entry["status"] for name, entry in record["stages"].items()},
            "touchstone": record.get("touchstone"), "error": record.get("error"), "record": str(record_path)}


def _supersede(paths: list[Path]) -> dict[str, str]:
    stamp = Workspace.utc()
    moved = {}
    for path in paths:
        if path.exists():
            target = Workspace.fresh(path.with_name(f"{path.stem}-superseded-{stamp}{path.suffix}"))
            path.rename(target)
            moved[str(path)] = str(target)
    return moved


def _sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()
