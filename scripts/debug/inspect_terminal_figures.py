#!/usr/bin/env python3
"""Capture every candidate pin figure for one saved schematic terminal."""

from __future__ import annotations

import argparse
import json
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "src"))

from codify_virtuoso.cadence.terminal_labels import read_terminal_figures
from codify_virtuoso.config import load_project_config
from codify_virtuoso.session import connect_verified


def write_record(path: Path, record: dict[str, object]) -> None:
    path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("library")
    parser.add_argument("cell")
    parser.add_argument("instance")
    parser.add_argument("terminal")
    parser.add_argument("--evidence-dir", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    args = parser.parse_args()
    args.evidence_dir.mkdir(parents=True, exist_ok=False)
    record_path = args.evidence_dir / "terminal-figures.json"
    record: dict[str, object] = {
        "status": "running",
        "stage": "connect_verified",
        "target": {"library": args.library, "cell": args.cell, "view": "schematic", "instance": args.instance, "terminal": args.terminal},
    }
    write_record(record_path, record)
    try:
        session = connect_verified(load_project_config(args.config))
        record["bridge"] = session.evidence
        record["stage"] = "read_terminal_figures"
        record["figures"] = read_terminal_figures(session.client, args.library, args.cell, args.instance, args.terminal)
        record["status"] = "read"
        write_record(record_path, record)
        print(json.dumps({"status": record["status"], "evidence": str(args.evidence_dir)}, indent=2))
        return 0
    except Exception as error:
        record.update({"status": "failed", "error": {"type": type(error).__name__, "message": str(error), "traceback": traceback.format_exc()}})
        write_record(record_path, record)
        print(json.dumps({"status": "failed", "stage": record["stage"], "evidence": str(args.evidence_dir), "error": str(error)}, indent=2), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
