"""codify signoff: Calibre DRC, LVS and PEX of one cell, named by CELL and a manifest filename in its design dir."""

from __future__ import annotations

import argparse
from pathlib import Path

from ..cadence.calibre_view import OPEN_MODES
from ..cadence.signoff import CHECK_STAGES
from ..operations import signoff as ops
from ..workspace.project import Workspace


def register(groups, common: argparse.ArgumentParser) -> None:
    group = groups.add_parser("signoff", help="Calibre DRC/LVS/PEX runs, batch DRC/LVS checks, Calibre Views",
                              parents=[common])
    verbs = group.add_subparsers(dest="verb", required=True, metavar="VERB")

    run = verbs.add_parser("run", parents=[common],
                           help="export the OA views and run every enabled Calibre stage (DRC, LVS, PEX)")
    run.add_argument("cell")
    run.add_argument("run_id", nargs="?", help="run directory name under <runs root>/signoff (default: CELL-signoff-default)")
    run.add_argument("--manifest", help="signoff manifest filename in the design dir (default: signoff.json)")
    run.add_argument("--plan", action="store_true", help="validate the manifest and name the run directory; run nothing")
    run.set_defaults(handler=_run, needs_workspace=True)

    check = verbs.add_parser("check", parents=[common],
                             help="Calibre DRC and LVS in batch (no Virtuoso session); one JSON verdict, exit 0 only on pass")
    check.add_argument("cell")
    check.add_argument("--manifest", help="signoff manifest filename in the design dir (default: signoff_required.json)")
    check.add_argument("--layout-view", help="layout view to check (default: the manifest's oa.layout_view)")
    check.add_argument("--schematic-view", help="replaces the manifest's oa.schematic_view")
    check.add_argument("--library", help="OA library (default: the workspace library)")
    check.add_argument("--stages", nargs="+", choices=CHECK_STAGES, default=list(CHECK_STAGES),
                       help="checks to run (default: drc lvs); a layout without a schematic uses --stages drc")
    check.add_argument("--cds-lib", type=Path, help="cds.lib that defines the library (default: the one beside the OA library)")
    check.add_argument("--replace", action="store_true",
                       help="replace the earlier check of this cell and view (its one fixed run folder and verdict); "
                            "a replaced verdict that had not passed moves to signoff/earlier/")
    check.add_argument("--plan", action="store_true", help="resolve the check and name its outputs; run nothing")
    check.set_defaults(handler=_check, needs_workspace=True)

    view = verbs.add_parser("calibre-view", parents=[common],
                            help="generate one Calibre View from a CALIBREVIEW PEX netlist, inside Virtuoso")
    view.add_argument("cell", help="cell the view is written onto")
    view.add_argument("--netlist", type=Path, required=True, help="CALIBREVIEW PEX netlist")
    view.add_argument("--cellmap", type=Path, help="the PDK's Calibre View cellmap (default: [signoff] calibre_cellmap)")
    view.add_argument("--view", default="calibre", help="view name (default: calibre)")
    view.add_argument("--library", help="output (and schematic) library (default: the workspace library)")
    view.add_argument("--open", dest="open_mode", choices=OPEN_MODES, default="don't_open",
                      help="whether Virtuoso opens the generated view")
    view.add_argument("--replace", action="store_true", help="release and delete an existing view of that name first")
    view.add_argument("--no-check-and-save", dest="check_and_save", action="store_false",
                      help="skip Check and Save of the generated view (large PEX views: it blocks Virtuoso)")
    view.add_argument("--plan", action="store_true", help="name the run directory; change nothing")
    view.set_defaults(handler=_calibre_view, needs_workspace=True)


def _run(args: argparse.Namespace, ws: Workspace):
    cell = ws.name(args.cell)
    run_id = ws.name(args.run_id, "run ID") if args.run_id else None
    if args.plan:
        return {"status": "planned", **ops.plan_signoff_run(ws, cell, run_id, args.manifest)}, 0
    result = ops.signoff_run(ws, cell, run_id, args.manifest)
    return result, 0 if result["status"] == "completed" else 1


def _check(args: argparse.Namespace, ws: Workspace):
    cell = ws.name(args.cell)
    options = dict(manifest_file=args.manifest, library=args.library, layout_view=args.layout_view,
                   schematic_view=args.schematic_view, stages=args.stages, cds_lib=args.cds_lib, replace=args.replace)
    if args.plan:
        return {"status": "planned", **ops.plan_check(ws, cell, **options)}, 0
    result = ops.check(ws, cell, **options)
    return result, 0 if result["passed"] else 1


def _calibre_view(args: argparse.Namespace, ws: Workspace):
    cell = ws.name(args.cell)
    cellmap = args.cellmap or ws.config.signoff.calibre_cellmap
    if cellmap is None:
        raise ValueError("no Calibre View cellmap: fill [signoff] calibre_cellmap in project.toml or pass --cellmap")
    options = dict(netlist=args.netlist, cellmap=cellmap, view=args.view, library=args.library,
                   open_mode=args.open_mode, replace=args.replace)
    if args.plan:
        return {"status": "planned", **ops.plan_calibre_view(ws, cell, **options)}, 0
    result = ops.calibre_view(ws, cell, check_and_save=args.check_and_save, **options)
    return result, 0 if result["status"] != "failed" else 1
