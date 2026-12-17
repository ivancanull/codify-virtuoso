"""codify netlist: the compact netlist readback of one saved schematic."""

from __future__ import annotations

import argparse

from ..operations import schematic as ops
from ..workspace.project import Workspace


def register(groups, common: argparse.ArgumentParser) -> None:
    group = groups.add_parser("netlist", help="netlist readbacks of saved schematics", parents=[common])
    verbs = group.add_subparsers(dest="verb", required=True, metavar="VERB")
    read = verbs.add_parser("read", parents=[common],
                            help="readback to designs/CELL/netlist-readback.json (<VIEW>-netlist-readback.json)")
    read.add_argument("cell")
    read.add_argument("--view", default="schematic")
    read.add_argument("--plan", action="store_true")
    read.set_defaults(handler=_read, needs_workspace=True)


def _read(args: argparse.Namespace, ws: Workspace):
    cell, view = ws.name(args.cell), ws.view(args.view)
    if args.plan:
        output = Workspace.fresh(ops.readback_path(ws, "netlist", cell, view))
        return {"status": "planned", "cell": cell, "view": view, "output": str(output)}, 0
    return ops.read_netlist_of(ws, cell, view), 0
