"""codify library: whole-library readbacks and design-directory reconciliation."""

from __future__ import annotations

import argparse

from ..operations import library as ops
from ..workspace.project import Workspace


def register(groups, common: argparse.ArgumentParser) -> None:
    group = groups.add_parser("library", help="whole-library readbacks and design-directory reconciliation",
                              parents=[common])
    verbs = group.add_subparsers(dest="verb", required=True, metavar="VERB")

    refresh = verbs.add_parser("refresh-readbacks", parents=[common],
                               help="replace every schematic cell's default schematic + netlist readback")
    refresh.add_argument("--plan", action="store_true")
    refresh.set_defaults(handler=_refresh, needs_workspace=True)

    reconcile = verbs.add_parser("reconcile", parents=[common],
                                 help="create a design dir per OA cell; archive dirs with no OA cell to ARCHIVE/")
    reconcile.add_argument("--plan", action="store_true")
    reconcile.add_argument("--apply", action="store_true",
                           help="required: move every design dir without an OA cell to ARCHIVE/ (review --plan first)")
    reconcile.set_defaults(handler=_reconcile, needs_workspace=True)


def _refresh(args: argparse.Namespace, ws: Workspace):
    if args.plan:
        return {"status": "planned", **ops.plan_refresh_readbacks(ws)}, 0
    result = ops.refresh_readbacks(ws)
    return result, 1 if result["status"] == "failed" else 0


def _reconcile(args: argparse.Namespace, ws: Workspace):
    if args.plan:
        plan = ops.plan_reconcile(ws)
        return {"status": "planned", **plan}, 1 if plan["collisions"] else 0
    if not args.apply:
        raise ValueError("--apply is required: reconcile moves design dirs to ARCHIVE/ in bulk (--plan lists them)")
    result = ops.reconcile(ws)
    return result, 1 if result["collisions"] else 0
