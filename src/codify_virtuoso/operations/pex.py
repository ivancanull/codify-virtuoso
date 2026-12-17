"""Native Calibre PEX of one OA layout view: LVS + xRC, a calibre_<version> view, its inventory, its netlist.

One run = the five steps every PEX caller repeated: LVS + xRC against the named schematic view (DRC off;
DRC is `codify signoff check`), LVS must be CORRECT, the Calibre View in Virtuoso (PDK cellmap from
[signoff] calibre_cellmap), the view's terminals and device counts, and its Virtuoso netlist export.
The command reports the terminals and counts; checking them against a design is the caller's.

Raw folders: <runs>/pex/CELL/<layout view> (Calibre) and <runs>/pex/CELL/<calibre view> (view + export).
Record: designs/CELL/pex/<calibre view>.json. `--replace` keeps the earlier folders and record under a
`-superseded-<UTC>` name and replaces the OA view.
"""

from __future__ import annotations

import collections
from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path

from ..cadence.calibre_report import overall_lvs_result
from ..cadence.calibre_view import generate_calibre_view
from ..cadence.cellview import _evaluate
from ..cadence.signoff import run_signoff, validate_manifest
from ..session import connect_verified
from ..workspace.project import Workspace
from . import OperationFailed, write_json
from .signoff import default_cds_lib


RECORD_NAME = "manifest.json"
DEFAULT_NETLIST = "{cell}.pex.netlist"


def native_view_name(layout_view: str) -> str:
    """layout_v2 -> calibre_v2; layout -> calibre."""
    return "calibre" + layout_view.removeprefix("layout")


def effective_spec(spec: dict, *, library: str, cell: str, layout_view: str, schematic_view: str) -> dict:
    """The template with this cell's OA identity, DRC off, and LVS + PEX (CALIBREVIEW) required."""
    spec = json.loads(json.dumps(spec))
    spec["run_id"] = f"{cell}-{layout_view}-pex"
    spec["oa"] = {**spec.get("oa", {}), "library": library, "cell": cell,
                  "layout_view": layout_view, "schematic_view": schematic_view}
    stages = spec.get("stages", {})
    if "drc" in stages:
        stages["drc"]["enabled"] = False
    for name in ("lvs", "pex"):
        if not stages.get(name, {}).get("enabled"):
            raise ValueError(f"the PEX spec must enable stages.{name}")
    if stages["pex"].get("netlist_format") != "CALIBREVIEW":
        raise ValueError("the PEX spec must write a CALIBREVIEW netlist (stages.pex.netlist_format)")
    return validate_manifest(spec)


def plan_run(ws: Workspace, cell: str, *, spec_file: str, layout_view: str, schematic_view: str,
             view: str | None = None, cellmap: Path | None = None, cds_lib: Path | None = None,
             replace: bool = False) -> dict[str, object]:
    cell = ws.name(cell)
    layout_view, schematic_view = ws.view(layout_view), ws.view(schematic_view)
    native = ws.view(view or native_view_name(layout_view))
    if native in (layout_view, schematic_view):
        raise ValueError(f"the Calibre view must not be the layout or schematic view: {native}")
    spec_path = ws.design_file(cell, spec_file, default_key="pex_spec")
    spec = effective_spec(json.loads(spec_path.read_text()), library=ws.config.library.name, cell=cell,
                          layout_view=layout_view, schematic_view=schematic_view)
    cellmap = cellmap or ws.config.signoff.calibre_cellmap
    if cellmap is None:
        raise ValueError("no Calibre View cellmap: fill [signoff] calibre_cellmap in project.toml or pass --cellmap")
    cds_lib = (cds_lib or default_cds_lib(ws)).resolve()
    for label, path in (("cellmap", cellmap), ("cds.lib", cds_lib)):
        if not Path(path).is_file():
            raise FileNotFoundError(f"{label} does not exist: {path}")
    fields = {"run_root": ws.config.run_root, "workspace_root": ws.root}
    pex_dir = ws.path("pex_run_dir", cell=cell, layout_view=layout_view, **fields)
    view_dir = ws.path("calibre_view_run_dir", cell=cell, view=native, **fields)
    record = ws.path("pex_record", cell=cell, native_view=native, **fields)
    existing = [str(p) for p in (pex_dir, view_dir, record) if p.exists()]
    if existing and not replace:
        raise FileExistsError(f"earlier PEX evidence exists (pass --replace to supersede it): {existing}")
    netlist = pex_dir / spec["stages"]["pex"].get("netlist_filename", DEFAULT_NETLIST).format(cell=cell)
    return {"cell": cell, "library": ws.config.library.name, "layout_view": layout_view,
            "schematic_view": schematic_view, "calibre_view": native, "spec": str(spec_path),
            "spec_sha256": _sha256(spec_path), "cellmap": str(cellmap), "cds_lib": str(cds_lib),
            "pex_run_dir": str(pex_dir), "view_run_dir": str(view_dir), "pex_netlist": str(netlist),
            "record": str(record), "supersedes": existing,
            "steps": ["connect_verified", "require layout + schematic views", "LVS + xRC (DRC off)",
                      "LVS CORRECT", "Calibre View", "terminals + device counts", "Virtuoso netlist export"]}


def run(ws: Workspace, cell: str, **options) -> dict[str, object]:
    options = dict(options)
    check_and_save = bool(options.pop("check_and_save", True))
    plan = plan_run(ws, cell, **options)
    replace = bool(options.get("replace"))
    cell, library, native = plan["cell"], plan["library"], plan["calibre_view"]
    pex_dir, view_dir, record_path = Path(plan["pex_run_dir"]), Path(plan["view_run_dir"]), Path(plan["record"])
    spec = effective_spec(json.loads(Path(plan["spec"]).read_text()), library=library, cell=cell,
                          layout_view=plan["layout_view"], schematic_view=plan["schematic_view"])

    session = connect_verified(ws.config, library_name=library)
    before = _views(session.client, library, cell)
    missing = {plan["layout_view"], plan["schematic_view"]} - set(before)
    if missing:
        raise FileNotFoundError(f"{library}/{cell} has no view {sorted(missing)}; views: {before}")
    if native in before and not replace:
        raise FileExistsError(f"{library}/{cell}/{native} exists (pass --replace to regenerate it)")

    superseded = _supersede([pex_dir, view_dir, record_path]) if replace else {}
    record: dict[str, object] = {
        "schema_version": "0.1", "kind": "native_pex", "status": "running",
        "started_at_utc": datetime.now(UTC).isoformat(), "oa": spec["oa"], "calibre_view": native,
        "spec": {"path": plan["spec"], "sha256": plan["spec_sha256"]}, "effective_spec": spec,
        "cellmap": plan["cellmap"], "cds_lib": plan["cds_lib"], "pex_run_dir": str(pex_dir),
        "view_run_dir": str(view_dir), "bridge": session.evidence, "views_before": before,
        "superseded": superseded,
    }
    record_path.parent.mkdir(parents=True, exist_ok=True)
    write_json(record_path, record)
    try:
        pex_dir.mkdir(parents=True)
        write_json(pex_dir / "pex_spec.json", spec)
        signoff = run_signoff(session.client, manifest=spec, run_dir=pex_dir, cds_lib=Path(plan["cds_lib"]))
        write_json(pex_dir / RECORD_NAME, signoff)
        record["failed_stages"] = signoff["failed_stages"]
        if signoff["failed_stages"]:
            raise RuntimeError(f"Calibre stages failed: {signoff['failed_stages']} (logs in {pex_dir})")
        report = pex_dir / f"{cell}.lvs.report"
        record["lvs"] = overall_lvs_result(report.read_text()) if report.is_file() else None
        if record["lvs"] != "CORRECT":
            raise RuntimeError(f"LVS is {record['lvs']}, not CORRECT: {report}")
        netlist = Path(plan["pex_netlist"])
        record["pex_netlist"] = {"path": str(netlist), "sha256": _sha256(netlist)}

        view_dir.mkdir(parents=True)
        made = generate_calibre_view(session.client, netlist=netlist, library=library, cell=cell, view=native,
                                     cellmap=Path(plan["cellmap"]), run_dir=view_dir, replace=replace,
                                     check_and_save=check_and_save)
        record["calibre_view_generation"] = made
        expression = f'dbOpenCellViewByType("{library}" "{cell}" "{native}" "schematic" "r")'
        instances = session.client.fetch(expression + "~>instances", ["name", "cellName"])
        terminals = session.client.fetch(expression + "~>terminals", ["name"])
        record["terminals"] = sorted(t["name"] for t in terminals)
        record["device_counts"] = dict(sorted(collections.Counter(i["cellName"] for i in instances).items()))
        record["instance_count"] = len(instances)

        exported = session.client.schematic.export_netlist(library, cell, view_dir / "export", view=native)
        deck = Path(exported["input_file"])
        if f"// View name: {native}" not in deck.read_text():
            raise RuntimeError(f"the export is not of {native}: {deck}")
        record["export"] = {"path": str(deck), "sha256": _sha256(deck)}
        record["views_after"] = _views(session.client, library, cell)
        record["status"] = "extracted_exported"
    except BaseException as error:
        record["status"] = "failed"
        record["error"] = f"{type(error).__name__}: {error}"
        record["finished_at_utc"] = datetime.now(UTC).isoformat()
        write_json(record_path, record)
        if not isinstance(error, Exception):
            raise
        raise OperationFailed({"status": "failed", "stage": "command", "record": str(record_path),
                               "error": record["error"]}) from error
    record["finished_at_utc"] = datetime.now(UTC).isoformat()
    write_json(record_path, record)
    return {"status": record["status"], "view": f"{library}/{cell}/{native}", "lvs": record["lvs"],
            "terminals": record["terminals"], "device_counts": record["device_counts"],
            "pex_netlist": record["pex_netlist"], "export": record["export"], "record": str(record_path),
            "superseded": superseded}


def _views(client, library: str, cell: str) -> list[str]:
    value = _evaluate(client, f'ddGetObj("{library}" "{cell}")~>views~>name', "view listing", 30)
    return sorted(value or [])


def _supersede(paths: list[Path]) -> dict[str, str]:
    """Keep each existing earlier folder or record under a -superseded-<UTC> name."""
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
