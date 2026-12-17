#!/usr/bin/env python3
"""Read saved-OA schematic geometry from one explicit named view."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
import json
from pathlib import Path
import sys

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "src"))

from codify_virtuoso.cadence.schematic_geometry import read_schematic_geometry, validate_saved_geometry
from codify_virtuoso.config import load_project_config
from codify_virtuoso.session import connect_verified


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("library")
    parser.add_argument("cell")
    parser.add_argument("output", type=Path)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--validate", action="store_true")
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(f"refusing to overwrite evidence: {args.output}")
    session = connect_verified(load_project_config(args.config), library_name=args.library)
    geometry = read_schematic_geometry(session.client, args.library, args.cell)
    record = {
        "schema_version": "0.1", "kind": "schematic_saved_oa_geometry_readback",
        "status": "complete", "captured_at_utc": datetime.now(UTC).isoformat(),
        "target": {"library": args.library, "cell": args.cell, "view": "schematic"},
        "bridge": session.evidence, "geometry": geometry,
    }
    if args.validate:
        record["validation"] = validate_saved_geometry(geometry)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": "complete", "output": str(args.output)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
