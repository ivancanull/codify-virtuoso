"""codify maestro: saved Maestro views of one cell, named by CELL and a manifest filename in its design dir."""

from __future__ import annotations

import argparse
from pathlib import Path

from ..operations import maestro as ops
from ..workspace.project import Workspace


FAILED = {"failed", "l4_partial_failure"}


def register(groups, common: argparse.ArgumentParser) -> None:
    group = groups.add_parser("maestro", help="create, read, sync, validate, run and convert saved Maestro views", parents=[common])
    verbs = group.add_subparsers(dest="verb", required=True, metavar="VERB")

    run = verbs.add_parser("run", parents=[common], help="fresh L2 readback, then L4 run of every enabled test")
    _cell_and_manifest(run)
    run.add_argument("--timeout", type=int, default=ops.DEFAULT_TIMEOUT_S, help="seconds per test")
    run.add_argument("--plan", action="store_true")
    run.set_defaults(handler=_run, needs_workspace=True)

    create = verbs.add_parser("create", parents=[common], help="create the manifest's Maestro view (L2); no simulation")
    _cell_and_manifest(create)
    modes = create.add_mutually_exclusive_group()
    modes.add_argument("--overwrite", action="store_true", help="read back, delete, create and read back again")
    modes.add_argument("--extend-existing", action="store_true", help="append only missing manifest tests")
    modes.add_argument("--sync-analysis-test", action="append", metavar="TEST",
                       help="update analysis options of one named saved test (repeatable)")
    modes.add_argument("--sync-variables", action="store_true", help="update only manifest-declared variables")
    create.add_argument("--plan", action="store_true")
    create.set_defaults(handler=_create, needs_workspace=True)

    point = verbs.add_parser("apply-point", parents=[common],
                             help="apply a design point's variables in place, verify (L2), optionally run (L4)")
    point.add_argument("cell")
    point.add_argument("source_deck", type=Path, help="exported Spectre deck the design point was simulated from")
    point.add_argument("--manifest", help="manifest filename in the design dir (default: maestro_manifest.json)")
    point.add_argument("--run", action="store_true", help="run the saved setup (L4) and copy its PSF to PSF-ASCII")
    point.add_argument("--keep-open", action="store_true", help="leave the Maestro window the run opened")
    point.add_argument("--close-background-sessions", action="store_true")
    point.add_argument("--timeout", type=int, default=ops.DEFAULT_TIMEOUT_S)
    point.add_argument("--plan", action="store_true", help="check the manifest against the deck offline; change nothing")
    point.set_defaults(handler=_apply_point, needs_workspace=True)

    convert = verbs.add_parser("convert-history", parents=[common],
                               help="copy one explicit history to PSF-ASCII under the run root (no session needed)")
    convert.add_argument("cell")
    convert.add_argument("history", help="explicit history name, e.g. Interactive.0 (never latest)")
    convert.add_argument("--view", default="maestro")
    convert.add_argument("--all", action="store_true", help="convert every readable file, not only the reader files")
    convert.add_argument("--tests", help="comma-separated test names (default: every test of the first point)")
    convert.add_argument("--plan", action="store_true")
    convert.set_defaults(handler=_convert, needs_workspace=True)

    read = verbs.add_parser("read", parents=[common], help="L2 readback of one saved Maestro view (read-only)")
    _cell_and_manifest(read)
    read.add_argument("--view", help="saved view (default: the manifest's maestro.view, else maestro)")
    read.add_argument("--run-id", help="explicit run ID (default: maestro-CELL[-VIEW]-l2-UTC)")
    read.set_defaults(handler=_read, needs_workspace=True)

    corners = verbs.add_parser("sync-corners", parents=[common],
                               help="L2 readback, create/update the manifest's PVT corners in place, L2 readback")
    _cell_and_manifest(corners)
    corners.add_argument("--plan", action="store_true", help="validate the manifest offline; change nothing")
    corners.set_defaults(handler=_sync_corners, needs_workspace=True)

    switch = verbs.add_parser("sync-switch-view-list", parents=[common],
                              help="set the manifest's switch view list on every test of the saved view (L2)")
    _cell_and_manifest(switch)
    switch.add_argument("--plan", action="store_true", help="validate the manifest offline; change nothing")
    switch.set_defaults(handler=_sync_switch_view_list, needs_workspace=True)

    check = verbs.add_parser("validate", parents=[common], help="validate one Maestro manifest offline (no Bridge)")
    _cell_and_manifest(check)
    check.set_defaults(handler=_validate, needs_workspace=True)


def _cell_and_manifest(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("cell")
    parser.add_argument("--manifest", help="manifest filename in the cell's design dir (default: maestro_manifest.json)")


def _done(result: dict) -> tuple[dict, int]:
    return result, 1 if result.get("status") in FAILED else 0


def _run(args: argparse.Namespace, ws: Workspace):
    cell = ws.name(args.cell)
    if args.plan:
        return {"status": "planned", **ops.plan_read_and_run(ws, cell, args.manifest)}, 0
    return _done(ops.read_and_run(ws, cell, args.manifest, timeout_s=args.timeout))


def _create(args: argparse.Namespace, ws: Workspace):
    cell = ws.name(args.cell)
    mode = ("extend_existing" if args.extend_existing else "sync_analysis" if args.sync_analysis_test
            else "sync_variables" if args.sync_variables else "create")
    if args.plan:
        return {"status": "planned", "mode": mode, **ops.plan_create(ws, cell, args.manifest, overwrite=args.overwrite)}, 0
    return _done(ops.create(ws, cell, args.manifest, overwrite=args.overwrite, mode=mode,
                            sync_tests=args.sync_analysis_test))


def _apply_point(args: argparse.Namespace, ws: Workspace):
    cell = ws.name(args.cell)
    if args.plan:
        return {"status": "planned", **ops.plan_apply_point(ws, cell, args.source_deck, args.manifest, run=args.run)}, 0
    return _done(ops.apply_point(ws, cell, args.source_deck, args.manifest, run=args.run,
                                 close_background=args.close_background_sessions, keep_open=args.keep_open,
                                 timeout_s=args.timeout))


def _convert(args: argparse.Namespace, ws: Workspace):
    cell = ws.name(args.cell)
    tests = args.tests.split(",") if args.tests else None
    if args.plan:
        return {"status": "planned", **ops.plan_convert_history(ws, cell, args.history, view=args.view,
                                                                all_files=args.all, tests=tests)}, 0
    return _done(ops.convert_history(ws, cell, args.history, view=args.view, all_files=args.all, tests=tests))


def _read(args: argparse.Namespace, ws: Workspace):
    cell = ws.name(args.cell)
    source = ws.design_file(cell, args.manifest, default_key="maestro_manifest", must_exist=args.manifest is not None)
    view = args.view or (ops._manifest_view(source) if source.is_file() else "maestro")
    result = ops.read_saved_setup(ws.config, library=ws.config.library.name, cell=cell, view=ws.view(view),
                                  run_id=ws.name(args.run_id, "run ID") if args.run_id else ws.run_id(cell, "l2", view=view),
                                  source_manifest=source if source.is_file() else None)
    return _done({**result, "cell": cell, "view": view})


def _sync_corners(args: argparse.Namespace, ws: Workspace):
    cell = ws.name(args.cell)
    if args.plan:
        return {"status": "planned", **ops.plan_sync_corners(ws, cell, args.manifest)}, 0
    return _done(ops.sync_corners(ws, cell, args.manifest))


def _sync_switch_view_list(args: argparse.Namespace, ws: Workspace):
    cell = ws.name(args.cell)
    if args.plan:
        return {"status": "planned", **ops.plan_sync_switch_view_list(ws, cell, args.manifest)}, 0
    return _done(ops.sync_switch_view_list(ws, cell, args.manifest))


def _validate(args: argparse.Namespace, ws: Workspace):
    return {**ops.validate(ws, ws.name(args.cell), args.manifest), "cell": args.cell}, 0
