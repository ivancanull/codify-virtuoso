"""codify schematic: render, validate, read back and capture saved OA schematics of one cell."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from ..operations import schematic as ops
from ..workspace.project import Workspace


def register(groups, common: argparse.ArgumentParser) -> None:
    group = groups.add_parser("schematic", help="create, validate, read back and capture saved schematics",
                              parents=[common])
    verbs = group.add_subparsers(dest="verb", required=True, metavar="VERB")

    create = verbs.add_parser("create", parents=[common],
                              help="render the manifest's schematic view (L2); --overwrite replaces it with readbacks")
    create.add_argument("cell")
    create.add_argument("--manifest", help="manifest filename in the cell's design dir (default: schematic_manifest.json)")
    _bindings(create)
    create.add_argument("--overwrite", action="store_true",
                        help="read back, delete, render and read back again (evidence schematic-overwrite-...)")
    create.add_argument("--plan", action="store_true", help="offline dry run of the manifest; change nothing")
    create.set_defaults(handler=_create, needs_workspace=True)

    validate = verbs.add_parser("validate", parents=[common],
                                help="offline dry run of any placed schematic manifest (no Bridge, no OA)")
    validate.add_argument("manifest", type=Path, help="manifest file path")
    _bindings(validate)
    validate.add_argument("--expected-library")
    validate.add_argument("--expected-cell")
    validate.add_argument("--expected-view")
    validate.set_defaults(handler=_validate, needs_workspace="optional")

    read = verbs.add_parser("read", parents=[common],
                            help="L2 readback to designs/CELL/schematic-readback.json (<VIEW>-readback.json)")
    read.add_argument("cell")
    read.add_argument("--view", default="schematic")
    read.add_argument("--plan", action="store_true")
    read.set_defaults(handler=_read, needs_workspace=True)

    image = verbs.add_parser("image", parents=[common],
                             help="screenshot the saved view in a temporary read-only window (+ JSON record)")
    image.add_argument("cell")
    image.add_argument("--view", default="schematic")
    image.add_argument("--output", type=Path,
                       help="image path (default: designs/CELL/evidence/schematic-image[-VIEW]-UTC.png)")
    image.add_argument("--keep-open", action="store_true", help="leave the window open after the capture")
    image.add_argument("--plan", action="store_true")
    image.set_defaults(handler=_image, needs_workspace=True)


def _bindings(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--structural-parameter", action="append", metavar="NAME=INTEGER",
                        help="bind one declared structural parameter (repeatable)")


def _create(args: argparse.Namespace, ws: Workspace):
    cell = ws.name(args.cell)
    if args.plan:
        return {"status": "planned", **ops.plan_create(ws, cell, args.manifest, bindings=args.structural_parameter,
                                                       overwrite=args.overwrite)}, 0
    return ops.create(ws, cell, args.manifest, bindings=args.structural_parameter, overwrite=args.overwrite), 0


def _validate(args: argparse.Namespace, ws: Workspace | None):
    expected = {"library": args.expected_library, "cell": args.expected_cell, "view": args.expected_view}
    supplied = [value is not None for value in expected.values()]
    if any(supplied) and not all(supplied):
        raise ValueError("--expected-library, --expected-cell and --expected-view must be supplied together")
    source = json.loads(args.manifest.read_text())
    _, summary = ops.validate_render_manifest(source, ops.parse_bindings(args.structural_parameter),
                                              expected if all(supplied) else None)
    return {**summary, "manifest": str(args.manifest.resolve())}, 0


def _read(args: argparse.Namespace, ws: Workspace):
    cell, view = ws.name(args.cell), ws.view(args.view)
    if args.plan:
        output = Workspace.fresh(ops.readback_path(ws, "schematic", cell, view))
        return {"status": "planned", "cell": cell, "view": view, "output": str(output)}, 0
    return ops.read_schematic_of(ws, cell, view), 0


def _image(args: argparse.Namespace, ws: Workspace):
    cell = ws.name(args.cell)
    if args.plan:
        return {"status": "planned", **ops.plan_image(ws, cell, args.view, args.output)}, 0
    return ops.capture_image(ws, cell, args.view, args.output, keep_open=args.keep_open), 0
