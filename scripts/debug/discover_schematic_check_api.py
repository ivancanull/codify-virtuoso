#!/usr/bin/env python3
"""Discover documented Cadence APIs for schematic-check warnings."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "src"))

from codify_virtuoso.cadence.schematic_check_api import discover_schematic_check_apis
from codify_virtuoso.config import load_project_config
from codify_virtuoso.session import connect_verified


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--config", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(f"refusing to overwrite evidence: {args.output}")
    session = connect_verified(load_project_config(args.config))
    record = {
        "status": "completed",
        "bridge": session.evidence,
        "apis": discover_schematic_check_apis(session.client),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"status": record["status"], "evidence": str(args.output)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
