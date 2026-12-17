"""codify emx: the Cadence EMX layout menu, a pin-aware GDS of one layout view, and one EMX extraction."""

from __future__ import annotations

import argparse
from pathlib import Path

from ..operations import emx as ops
from ..workspace.project import Workspace


def register(groups, common: argparse.ArgumentParser) -> None:
    group = groups.add_parser("emx", help="Cadence EMX: layout menu, pin-aware GDS, extraction runs", parents=[common])
    verbs = group.add_subparsers(dest="verb", required=True, metavar="VERB")

    load = verbs.add_parser("load", parents=[common],
                            help="load the EMX menu, pointed at the [emx] process file; evidence under evidence/emx-interface")
    load.add_argument("--plan", action="store_true", help="check the [emx] files and name the evidence; no session")
    load.set_defaults(handler=_load, needs_workspace=True)

    gds = verbs.add_parser("gds", parents=[common],
                           help="pin-aware strmout of one layout view (-pinAttNum 1 + object map) into "
                                "<runs>/emx/CELL/<view>-gds-<UTC>; prints the GDS path and sha256")
    gds.add_argument("cell")
    gds.add_argument("--view", dest="layout_view", required=True, help="layout view to stream out")
    gds.add_argument("--hier-depth", type=int, default=32)
    gds.add_argument("--plan", action="store_true", help="name the output and the strmout command; run nothing")
    gds.set_defaults(handler=_gds, needs_workspace=True)

    run = verbs.add_parser("run", parents=[common],
                           help="one EMX extraction from an explicit codify-emx-run/1 input JSON into its raw_run")
    run.add_argument("input", type=Path, help="emx_input.json (gds_file + gds_sha256, ports, sweep, solver options, raw_run)")
    run.add_argument("--replace", action="store_true",
                     help="keep an existing raw_run as -superseded-<UTC> (completed) or -failed-<UTC>, then run")
    run.add_argument("--plan", action="store_true", help="check inputs and show this host's EMX memory budget; run nothing")
    run.set_defaults(handler=_run, needs_workspace=False)


def _load(args: argparse.Namespace, ws: Workspace):
    if args.plan:
        return {"status": "planned", **ops.plan_load(ws)}, 0
    return ops.load(ws), 0


def _gds(args: argparse.Namespace, ws: Workspace):
    options = dict(layout_view=args.layout_view, hier_depth=args.hier_depth)
    if args.plan:
        return {"status": "planned", **ops.plan_gds(ws, args.cell, **options)}, 0
    return ops.gds(ws, args.cell, **options), 0


def _run(args: argparse.Namespace, _parser):
    if args.plan:
        return {"status": "planned", **ops.plan_run(args.input, replace=args.replace)}, 0
    result = ops.run(args.input, replace=args.replace)
    return result, 0 if result["status"] == "completed" else 1
