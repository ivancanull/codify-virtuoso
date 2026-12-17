"""codify spectre: standalone Spectre campaigns of one design (saved-Maestro export, flat coordinates)."""

from __future__ import annotations

import argparse

from ..operations import spectre as ops
from ..workspace.project import Workspace


def register(groups, common: argparse.ArgumentParser) -> None:
    group = groups.add_parser("spectre", help="standalone Spectre campaigns of one design", parents=[common])
    verbs = group.add_subparsers(dest="verb", required=True, metavar="VERB")

    campaign = verbs.add_parser("campaign", parents=[common],
                                help="export the saved-Maestro tests once and run every coordinate (fresh raw run)")
    campaign.add_argument("cell")
    campaign.add_argument("--run-id", help="fresh raw-run identity (default: CELL-spectre-UTC with nanoseconds)")
    campaign.add_argument("--manifest", help="campaign filename in the design dir (default: spectre_manifest.json)")
    campaign.add_argument("--coordinates", help="coordinate filename in the design dir (default: coordinate_examples.json)")
    campaign.add_argument("--plan", action="store_true", help="validate the manifests and the run root offline; run nothing")
    campaign.set_defaults(handler=_campaign, needs_workspace=True)


def _campaign(args: argparse.Namespace, ws: Workspace):
    names = {"run_id": args.run_id, "manifest_file": args.manifest, "coordinates_file": args.coordinates}
    if args.plan:
        return {"status": "planned", **ops.plan_campaign(ws, args.cell, **names)}, 0
    result = ops.campaign(ws, args.cell, **names)
    return result, 0 if result["status"] in ops.FINISHED else 1
