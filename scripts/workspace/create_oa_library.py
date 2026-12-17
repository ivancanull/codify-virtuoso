#!/usr/bin/env python3
"""Create one new OA library bound to an existing technology library, and record evidence."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
import json
from pathlib import Path
import sys

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "src"))

from codify_virtuoso.cadence.library_create import create_oa_library
from codify_virtuoso.config import load_project_config
from codify_virtuoso.session import connect_verified


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--library", required=True)
    parser.add_argument("--path", type=Path, required=True, help="absolute new library directory")
    parser.add_argument("--technology-library", required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if args.evidence.exists():
        raise FileExistsError(f"refusing to overwrite evidence: {args.evidence}")
    config = load_project_config(args.config)
    session = connect_verified(config)
    record = {"schema_version": "0.1", "kind": "oa_library_creation", "status": "running",
              "started_at_utc": datetime.now(UTC).isoformat(), "bridge": session.evidence,
              "request": {"library": args.library, "path": str(args.path),
                          "technology_library": args.technology_library, "apply": args.apply}}
    args.evidence.parent.mkdir(parents=True, exist_ok=True)
    args.evidence.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    try:
        record["result"] = create_oa_library(session.client, args.library, args.path,
                                             args.technology_library, apply=args.apply)
        record["status"] = record["result"]["status"]
    except Exception as error:
        record["status"] = "failed"
        record["error"] = f"{type(error).__name__}: {error}"
    record["finished_at_utc"] = datetime.now(UTC).isoformat()
    args.evidence.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": record["status"], "evidence": str(args.evidence), **({"error": record["error"]} if "error" in record else {})}, indent=2))
    return 0 if record["status"] in ("created", "planned") else 1


if __name__ == "__main__":
    raise SystemExit(main())
