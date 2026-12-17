"""codify pex: native Calibre PEX of one layout view into a calibre_<version> view, with inventory and export."""

from __future__ import annotations

import argparse
from pathlib import Path

from ..operations import pex as ops
from ..workspace.project import Workspace


def register(groups, common: argparse.ArgumentParser) -> None:
    group = groups.add_parser("pex", help="native Calibre PEX (LVS + xRC -> Calibre View -> export)", parents=[common])
    verbs = group.add_subparsers(dest="verb", required=True, metavar="VERB")

    run = verbs.add_parser("run", parents=[common],
                           help="LVS + xRC (DRC off), LVS CORRECT, Calibre View, terminals + device counts, "
                                "netlist export; record designs/CELL/pex/<view>.json")
    run.add_argument("cell")
    run.add_argument("--spec", help="signoff template with the LVS + PEX stages: a filename in designs/CELL "
                                    "(default: pex_required.json) or a path")
    run.add_argument("--layout-view", required=True, help="layout view to extract")
    run.add_argument("--schematic-view", required=True, help="schematic view LVS compares against")
    run.add_argument("--view", help="Calibre View name (default: calibre<layout view without 'layout'>)")
    run.add_argument("--cellmap", type=Path, help="Calibre View cellmap (default: [signoff] calibre_cellmap)")
    run.add_argument("--cds-lib", type=Path, help="cds.lib that defines the library (default: the one beside the OA library)")
    run.add_argument("--replace", action="store_true",
                     help="keep earlier raw folders and record as -superseded-<UTC>, regenerate the OA view")
    run.add_argument("--no-check-and-save", dest="check_and_save", action="store_false",
                     help="skip Check and Save of the generated Calibre View (large views: it blocks Virtuoso)")
    run.add_argument("--plan", action="store_true", help="resolve the run and name its outputs; run nothing")
    run.set_defaults(handler=_run, needs_workspace=True)


def _run(args: argparse.Namespace, ws: Workspace):
    options = dict(spec_file=args.spec, layout_view=args.layout_view, schematic_view=args.schematic_view,
                   view=args.view, cellmap=args.cellmap, cds_lib=args.cds_lib, replace=args.replace)
    if args.plan:
        return {"status": "planned", **ops.plan_run(ws, args.cell, **options)}, 0
    result = ops.run(ws, args.cell, check_and_save=args.check_and_save, **options)
    return result, 0 if result["status"] == "extracted_exported" else 1
