"""Whole-library operations on the one writable OA library: delete a view, refresh every readback,
reconcile the design directories with the OA cells."""

from __future__ import annotations

from datetime import UTC, datetime
import json
from pathlib import Path
import shutil
import time

from ..workspace.project import Workspace
from . import schematic
from .maestro import delete_saved_view


ARCHIVE_PROBE = "PROBE"  # any valid cell name; only the parent directory of its archive path is used


# ---- view delete -------------------------------------------------------------------------------


def plan_delete_view(ws: Workspace, cell: str, view: str) -> dict[str, object]:
    view = ws.view(view)
    evidence = Workspace.fresh(ws.path("view_delete_evidence", cell=cell, view=view, kind="schematic", utc=ws.utc()))
    return {"library": ws.config.library.name, "cell": cell, "view": view, "evidence": str(evidence),
            "steps": ["check_exists", "refuse_if_a_maestro_session_holds_it", "delete", "check_gone"]}


def delete_view(ws: Workspace, cell: str, view: str) -> dict[str, object]:
    """Irreversible OA delete of one explicit cellview, with its own evidence record."""
    plan = plan_delete_view(ws, cell, view)
    result = delete_saved_view(ws.config, library=plan["library"], cell=cell, view=plan["view"],
                               evidence_dir=Path(plan["evidence"]))
    return {**result, "cell": cell, "view": plan["view"]}


# ---- refresh readbacks -------------------------------------------------------------------------


def schematic_cells(ws: Workspace) -> list[str]:
    """OA cells with a schematic view, sorted bytewise (LC_ALL=C)."""
    oa_root = ws.config.library.oa_root
    return sorted((p.name for p in oa_root.iterdir() if _real_dir(p) and (p / "schematic").is_dir()),
                  key=lambda name: name.encode())


def plan_refresh_readbacks(ws: Workspace) -> dict[str, object]:
    oa_root = ws.config.library.oa_root
    if not oa_root.is_dir():
        raise NotADirectoryError(f"OA root is not a directory: {oa_root}")
    batch = Workspace.fresh(Path(ws.layout["library_refresh_evidence"].format(
        workspace_root=ws.root, utc_ns=_utc_ns())))
    cells = schematic_cells(ws)
    return {"oa_root": str(oa_root), "evidence": str(batch), "status_table": str(batch / "status.tsv"),
            "cells": cells, "replaces": [str(schematic.readback_path(ws, kind, cell))
                                         for cell in cells if _valid(cell)
                                         for kind in ("schematic", "netlist")]}


def refresh_readbacks(ws: Workspace) -> dict[str, object]:
    """Replace every default-view schematic and netlist readback, one status row per cell."""
    plan = plan_refresh_readbacks(ws)
    session = ws.session()   # the Bridge preflight, before any evidence is replaced
    batch = Path(plan["evidence"])
    logs = batch / "logs"
    logs.mkdir(parents=True)
    rows = ["cell\tschematic\tnetlist"]
    table: dict[str, dict[str, str]] = {}
    count = 0
    for cell in plan["cells"]:
        if not _valid(cell):
            rows.append(f"{cell}\tskipped_invalid_name\tskipped_invalid_name")
            table[cell] = {"schematic": "skipped_invalid_name", "netlist": "skipped_invalid_name"}
            continue
        count += 1
        outputs = {kind: schematic.readback_path(ws, kind, cell) for kind in ("schematic", "netlist")}
        try:
            for output in outputs.values():
                output.unlink(missing_ok=True)
        except OSError:
            rows.append(f"{cell}\treplace_failed\treplace_failed")
            table[cell] = {"schematic": "replace_failed", "netlist": "replace_failed"}
            continue
        status = {}
        for kind, read in (("schematic", schematic.read_schematic_of), ("netlist", schematic.read_netlist_of)):
            stdout, stderr = logs / f"{cell}.{kind}.stdout", logs / f"{cell}.{kind}.stderr"
            try:
                result = read(ws, cell, session=session)
                stdout.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
                stderr.write_text("", encoding="utf-8")
                status[kind] = "complete"
            except Exception as error:
                stdout.write_text("", encoding="utf-8")
                stderr.write_text(f"{type(error).__name__}: {error}\n", encoding="utf-8")
                status[kind] = "failed"
        rows.append(f"{cell}\t{status['schematic']}\t{status['netlist']}")
        table[cell] = status
    status_table = batch / "status.tsv"
    status_table.write_text("\n".join(rows) + "\n", encoding="utf-8")
    failed = any(v != "complete" for row in table.values() for v in row.values())
    return {"status": "failed" if failed else "complete", "schematic_cells": count, "evidence": str(batch),
            "status_table": str(status_table), "bridge": session.evidence,
            "failed_cells": sorted(c for c, row in table.items() if any(v != "complete" for v in row.values()))}


# ---- reconcile ---------------------------------------------------------------------------------


def plan_reconcile(ws: Workspace) -> dict[str, object]:
    """Which design directories to create (OA cell without one) and archive (directory without an OA cell)."""
    oa_root = ws.config.library.oa_root
    designs_root = ws.design_dir(ARCHIVE_PROBE).parent
    archive_root = ws.path("design_archive_dir", cell=ARCHIVE_PROBE).parent
    for label, path in (("OA library root", oa_root), ("designs root", designs_root)):
        if not path.is_dir():
            raise NotADirectoryError(f"{label} is not a directory: {path}")
    oa_cells = {p.name for p in oa_root.iterdir()
                if _real_dir(p) and any(_real_dir(c) and not c.name.startswith(".") for c in p.iterdir())}
    design_cells = {p.name for p in designs_root.iterdir() if _real_dir(p) and p != archive_root}
    plan: dict[str, list] = {"unchanged": [], "create": [], "archive": [], "collisions": []}
    for cell in _sorted(oa_cells):
        plan["unchanged" if cell in design_cells else "create"].append(cell)
    for cell in _sorted(design_cells - oa_cells):
        target = archive_root / cell
        if target.exists() or target.is_symlink():
            plan["collisions"].append({"cell": cell, "existing": str(target)})
        else:
            plan["archive"].append(cell)
    return {"oa_root": str(oa_root), "designs_root": str(designs_root), "archive_root": str(archive_root), **plan}


def reconcile(ws: Workspace) -> dict[str, object]:
    plan = plan_reconcile(ws)
    designs_root, archive_root = Path(plan["designs_root"]), Path(plan["archive_root"])
    for cell in plan["create"]:
        (designs_root / cell).mkdir()
    for cell in plan["archive"]:
        archive_root.mkdir(parents=True, exist_ok=True)
        shutil.move(str(designs_root / cell), str(archive_root / cell))
    return {"status": "collision" if plan["collisions"] else "reconciled",
            "unchanged": plan["unchanged"], "created": plan["create"], "archived": plan["archive"],
            "collisions": plan["collisions"], "designs_root": plan["designs_root"], "archive_root": plan["archive_root"]}


# ---- helpers -----------------------------------------------------------------------------------


def _valid(cell: str) -> bool:
    try:
        Workspace.name(cell)
    except ValueError:
        return False
    return True


def _real_dir(path: Path) -> bool:
    """`find -type d`: a directory, not a link to one."""
    return path.is_dir() and not path.is_symlink()


def _sorted(names) -> list[str]:
    return sorted(names, key=lambda name: name.encode())


def _utc_ns() -> str:
    """`date -u +%Y%m%dT%H%M%S%NZ`: seconds plus nine nanosecond digits."""
    ns = time.time_ns()
    return f"{datetime.fromtimestamp(ns // 1_000_000_000, UTC):%Y%m%dT%H%M%S}{ns % 1_000_000_000:09d}Z"
