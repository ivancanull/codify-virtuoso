"""codify deck: deck-level experiments (no Virtuoso session needed)."""

from __future__ import annotations

import argparse
from pathlib import Path

from ..operations import deck as ops
from ..workspace.project import Workspace


def register(groups, common: argparse.ArgumentParser) -> None:
    group = groups.add_parser("deck", help="run and read deck-edit experiments (cases x tests)", parents=[common])
    verbs = group.add_subparsers(dest="verb", required=True, metavar="VERB")

    run = verbs.add_parser("run", parents=[common], help="run a declared cases file as retained standalone Spectre jobs")
    run.add_argument("cases", type=Path, help="deck_experiment_cases_v1 JSON (paths in it are relative to it)")
    run.add_argument("run_id", help="run identity below the configured raw run root")
    run.add_argument("--workers", type=int, default=4)
    run.add_argument("--timeout", type=int, default=1800, help="seconds per Spectre job")
    run.add_argument("--replace", action="store_true", help="replace this run ID (the experiment's one replaceable default)")
    run.add_argument("--plan", action="store_true", help="validate the cases and edits offline; run nothing")
    run.set_defaults(handler=_run, needs_workspace=True)

    read = verbs.add_parser("read", parents=[common], help="generic readout of one run: status, DC scalars, op points, sweeps")
    read.add_argument("run_id")
    read.add_argument("--output", type=Path, required=True, help="JSON file to write (must not exist)")
    read.add_argument("--dc-test", help="test whose dcOp.dc scalars are read")
    read.add_argument("--oppoint-test", help="test whose dcOpInfo.info operating points are read")
    read.add_argument("--instances", nargs="*", default=[], help="hierarchical instance names for --oppoint-test")
    read.add_argument("--fields", nargs="*", default=[], help="operating-point fields, e.g. ic vce betadc")
    read.add_argument("--sweep-test", help="test whose indexed sweep files are inventoried")
    read.set_defaults(handler=_read, needs_workspace=True)


def _run(args: argparse.Namespace, ws: Workspace):
    run_id = ws.name(args.run_id, "run ID")
    if args.plan:
        return {"status": "planned", **ops.plan_deck_cases(ws.config, args.cases, run_id)}, 0
    result = ops.run_deck_cases(ws.config, args.cases, run_id, workers=args.workers, timeout_s=args.timeout,
                                replace=args.replace)
    return result, 0 if result["status"] == "completed" else 1


def _read(args: argparse.Namespace, ws: Workspace):
    run_root = ws.config.raw_run_root / ws.name(args.run_id, "run ID")
    if not run_root.is_dir():
        raise FileNotFoundError(f"deck run does not exist: {run_root}")
    result = ops.read_deck_run(run_root, args.output, dc_test=args.dc_test, oppoint_test=args.oppoint_test,
                               instances=args.instances, fields=args.fields, sweep_test=args.sweep_test)
    return result, 0
