#!/usr/bin/env python3
"""Capture read-only symbol terminals and base-cell CDF for one OA device."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "src"))

from codify_virtuoso.config import load_project_config
from codify_virtuoso.cadence.device_reader import read_device, require_identifier
from codify_virtuoso.session import connect_verified

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", required=True, type=lambda value: require_identifier(value, "library"))
    parser.add_argument("--cell", required=True, type=lambda value: require_identifier(value, "cell"))
    parser.add_argument("--view", default=None, choices=("symbol",))
    parser.add_argument("--config", type=Path, required=True, help="project TOML configuration")
    parser.add_argument("--output", type=Path, required=True, help="new JSON evidence path")
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(f"refusing to overwrite existing evidence: {args.output}")

    config = load_project_config(args.config)
    session = connect_verified(config)
    record = read_device(session.client, args.library, args.cell, args.view or config.default_view)
    record.update({
        "schema_version": "0.1",
        "captured_at_utc": datetime.now(UTC).isoformat(),
        "bridge": session.evidence,
    })
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
