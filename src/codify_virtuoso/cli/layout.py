"""codify layout: read-only PDK device captures, and the build -> signoff -> EMX chain of a committed vdraw layout."""

from __future__ import annotations

import argparse
from pathlib import Path

from ..cadence.layout_reader import DEFAULT_MARKER_LAYER
from ..operations import chain as chain_ops
from ..operations import layout as ops
from ..workspace.project import Workspace


def register(groups, common: argparse.ArgumentParser) -> None:
    group = groups.add_parser("layout", help="PDK device captures; evaluate a committed vdraw layout (chain)", parents=[common])
    verbs = group.add_subparsers(dest="verb", required=True, metavar="VERB")

    inventory = verbs.add_parser("inventory", parents=[common],
                                 help="capture the evaluated layout PCell of explicit devices as compact JSON")
    inventory.add_argument("devices", nargs="*", metavar="DEVICE", help="device cell with a layout view")
    inventory.add_argument("--all-layout-cells", action="store_true",
                           help="every cell of --library that has a layout view (instead of DEVICE...)")
    inventory.add_argument("--library", help="device library (default: the workspace's logical technology library)")
    inventory.add_argument("--expected-technology",
                           help="technology the scratch library must be attached to (default: the workspace's)")
    inventory.add_argument("--scratch-library", required=True,
                           help="library attached to the PDK technology that hosts the unsaved scratch cellview")
    inventory.add_argument("--scratch-cell", required=True,
                           help="cell name for the scratch cellview; must not exist in the scratch library")
    inventory.add_argument("--parameter-sets", type=Path,
                           help='JSON {"<cell>": [{"name": str, "values": {param: value}}]} evaluated after the defaults')
    inventory.add_argument("--marker-layer", default=DEFAULT_MARKER_LAYER,
                           help="layer whose labels mark a refused PCell evaluation (default: marker)")
    output = inventory.add_mutually_exclusive_group(required=True)
    output.add_argument("--set", dest="set_name", help="named device set: vdraw/symbols/_layout/<SET>")
    output.add_argument("--output-dir", type=Path, help="explicit directory for <cell>.json and layout-index.json")
    inventory.add_argument("--plan", action="store_true", help="validate the selection and name the outputs; read nothing")
    inventory.set_defaults(handler=_inventory, needs_workspace=True)

    chain = verbs.add_parser("chain", parents=[common],
                             help="build a committed vdraw layout in OA, DRC/LVS it, and EMX it only when asked; one folder per layout "
                                  "commit (<runs>/chain/CELL/<commit12>) with chain.json")
    chain.add_argument("cell")
    chain.add_argument("--data", help="vdraw layout data: a filename in designs/CELL (default: layout.json) or a path; "
                                      "must be committed and unmodified")
    chain.add_argument("--view", help="layout view to build into (default: the data's view); replaced in place")
    chain.add_argument("--schematic-view", help="LVS reference (required for the signoff stage)")
    chain.add_argument("--stages", nargs="+", choices=chain_ops.STAGES, default=list(chain_ops.DEFAULT_STAGES),
                       help="build, build signoff (default), or build signoff emx; EMX is slow, name it only "
                            "when the EM response is the measurement")
    chain.add_argument("--signoff", help="DRC/LVS manifest: filename in designs/CELL (default: signoff_required.json) or a path")
    chain.add_argument("--emx", help="EMX settings {ports, sweep_Hz, solver_options}: filename in designs/CELL "
                                     "(default: emx.json) or a path")
    chain.add_argument("--replace", action="store_true",
                       help="re-evaluate a commit; the earlier folder and record are kept as -superseded-<UTC>")
    chain.add_argument("--plan", action="store_true", help="resolve identity, stages and folders; touch nothing")
    chain.set_defaults(handler=_chain, needs_workspace=True)


def _inventory(args: argparse.Namespace, ws: Workspace):
    if bool(args.devices) == args.all_layout_cells:
        raise ValueError("name DEVICE... or pass --all-layout-cells (exactly one)")
    output_dir = args.output_dir if args.output_dir is not None else ops.inventory_dir(ws, args.set_name)
    technology = args.expected_technology or ws.config.logical_technology_library
    options = dict(output_dir=output_dir, library=args.library or ws.config.logical_technology_library,
                   technology=technology, scratch_library=args.scratch_library, scratch_cell=args.scratch_cell,
                   cells=None if args.all_layout_cells else args.devices, parameter_sets=args.parameter_sets,
                   marker_layer=args.marker_layer)
    if args.plan:
        return {"status": "planned", **ops.plan_inventory(ws, **options)}, 0
    result = ops.capture_inventory(ws, **options)
    return result, 0 if result["status"] == "completed" else 1


def _chain(args: argparse.Namespace, ws: Workspace):
    options = dict(data=args.data, view=args.view, schematic_view=args.schematic_view, stages=args.stages,
                   emx=args.emx, signoff=args.signoff, replace=args.replace)
    if args.plan:
        return {"status": "planned", **chain_ops.plan_chain(ws, args.cell, **options)}, 0
    result = chain_ops.run_chain(ws, args.cell, **options)
    return result, 0 if result["status"] == "completed" else 1
