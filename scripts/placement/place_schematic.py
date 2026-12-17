#!/usr/bin/env python3
"""Place one explicit schematic manifest using live master geometry."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "src"))

from codify_virtuoso.cadence.device_reader import read_device
from codify_virtuoso.cadence.schematic_placement import plan_placement
from codify_virtuoso.config import load_project_config
from codify_virtuoso.session import connect_verified


def _anchor(value: str) -> tuple[str, float, float]:
    fields = value.split(",")
    if len(fields) != 3:
        raise argparse.ArgumentTypeError("anchor must be INSTANCE,X,Y")
    try:
        return fields[0], float(fields[1]), float(fields[2])
    except ValueError as error:
        raise argparse.ArgumentTypeError("anchor coordinates must be numeric") from error


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("placed", type=Path)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--cell", required=True)
    parser.add_argument("--anchor", action="append", default=[], type=_anchor)
    parser.add_argument("--minimum-clearance", type=float, default=0.25)
    args = parser.parse_args()
    if args.placed.exists() or args.evidence.exists():
        raise FileExistsError("refusing to overwrite placed manifest or planning evidence")
    manifest = json.loads(args.source.read_text(encoding="utf-8"))
    manifest["cell"] = args.cell
    session = connect_verified(load_project_config(args.config), library_name=manifest["library"])
    masters = {}
    for instance in manifest["instances"]:
        key = f"{instance['lib']}/{instance['cell']}/{instance['view']}"
        if key not in masters:
            device = read_device(session.client, instance["lib"], instance["cell"], instance["view"])
            masters[key] = {"selection_boxes": device["symbol"]["selection_boxes"]}
    placed, evidence = plan_placement(manifest, masters, hard_anchors=args.anchor, minimum_clearance=args.minimum_clearance)
    evidence["bridge"] = session.evidence
    evidence["graphviz_version"] = subprocess.run(["dot", "-V"], text=True, capture_output=True, check=True).stderr.strip()
    args.placed.parent.mkdir(parents=True, exist_ok=True)
    args.evidence.parent.mkdir(parents=True, exist_ok=True)
    args.placed.write_text(json.dumps(placed, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    args.evidence.write_text(json.dumps(evidence, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": "placed", "manifest": str(args.placed), "evidence": str(args.evidence)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
