"""codify oa: OA library operations on the project library."""

from __future__ import annotations

import argparse
from pathlib import Path

from ..operations import oa as ops
from ..workspace.project import Workspace


def register(groups, common: argparse.ArgumentParser) -> None:
    group = groups.add_parser("oa", help="OA library operations on the project library", parents=[common])
    verbs = group.add_subparsers(dest="verb", required=True, metavar="VERB")

    copy = verbs.add_parser("copy", parents=[common],
                            help="bind the project library and copy declared source cellviews into it (no overwrite)")
    copy.add_argument("--source-library", required=True)
    copy.add_argument("--copy", action="append", type=_copy, required=True, metavar="CELL:VIEW:VIEW_TYPE[:TARGET_CELL]",
                      help="one source cellview (repeatable); TARGET_CELL copies it to another cell name")
    copy.add_argument("--output", type=Path, required=True, help="new JSON evidence path (must not exist)")
    copy.add_argument("--plan", action="store_true", help="name the copies and the evidence; no session")
    copy.set_defaults(handler=_copy_cellviews, needs_workspace=True)


def _copy(value: str):
    try:
        return ops.parse_copy(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from error


def _copy_cellviews(args: argparse.Namespace, ws: Workspace):
    names = {"source_library": args.source_library, "copies": list(args.copy), "output": args.output}
    if args.plan:
        return {"status": "planned", **ops.plan_copy(ws.config, **names)}, 0
    return ops.copy_cellviews(ws.config, **names), 0
