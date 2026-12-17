"""codify view: one explicit OA cellview of the configured library."""

from __future__ import annotations

import argparse

from ..operations import library as ops
from ..workspace.project import Workspace


def register(groups, common: argparse.ArgumentParser) -> None:
    group = groups.add_parser("view", help="delete one explicit OA cellview", parents=[common])
    verbs = group.add_subparsers(dest="verb", required=True, metavar="VERB")
    delete = verbs.add_parser("delete", parents=[common],
                              help="irreversible delete of CELL/VIEW (refused while a Maestro session holds it)")
    delete.add_argument("cell")
    delete.add_argument("view")
    delete.add_argument("--apply", action="store_true", help="required: perform the irreversible OA delete")
    delete.add_argument("--plan", action="store_true")
    delete.set_defaults(handler=_delete, needs_workspace=True)


def _delete(args: argparse.Namespace, ws: Workspace):
    cell = ws.name(args.cell)
    if args.plan:
        return {"status": "planned", **ops.plan_delete_view(ws, cell, args.view)}, 0
    if not args.apply:
        raise ValueError("--apply is required to delete an OA view (--plan shows what would be deleted)")
    return ops.delete_view(ws, cell, args.view), 0
