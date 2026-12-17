#!/usr/bin/env python3
"""Generate and read back one explicit OA symbol from its saved schematic."""

from __future__ import annotations

import argparse
import json
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "src"))

from codify_virtuoso.config import load_project_config
from codify_virtuoso.session import connect_verified


def write_json(path: Path, value: dict[str, object]) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", required=True)
    parser.add_argument("--cell", required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--evidence-dir", type=Path, required=True)
    parser.add_argument("--source-view", default="schematic",
                        help="schematic-type view the symbol is generated from")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if not args.apply:
        parser.error("--apply is required to generate a symbol")
    if args.evidence_dir.exists():
        raise FileExistsError(f"refusing to overwrite evidence: {args.evidence_dir}")
    args.evidence_dir.mkdir(parents=True)
    record_path = args.evidence_dir / "manifest.json"
    record: dict[str, object] = {
        "status": "running",
        "operation": "generate_symbol_from_schematic",
        "target": {"library": args.library, "cell": args.cell, "source_view": args.source_view, "view": "symbol"},
    }
    write_json(record_path, record)
    try:
        config = load_project_config(args.config)
        session = connect_verified(config, library_name=args.library)
        record["bridge"] = session.evidence
        generated = session.client.symbol.generate_from_schematic(
            args.library, args.cell, schematic_view=args.source_view,
            sort_pins="geometric", overwrite=True, timeout=60
        )
        record["generated"] = {
            "action": generated.action,
            "terminal_names": list(generated.terminal_names),
            "pin_order": list(generated.pin_order),
        }
        record["symbol_readback"] = session.client.symbol.read_ports(args.library, args.cell)
        record["status"] = "verified"
        write_json(record_path, record)
    except Exception as error:
        record["status"] = "failed"
        record["error"] = {"type": type(error).__name__, "message": str(error), "traceback": traceback.format_exc()}
        write_json(record_path, record)
        print(json.dumps({"status": "failed", "evidence": str(args.evidence_dir), "error": str(error)}, indent=2), file=sys.stderr)
        return 1
    print(json.dumps({"status": "verified", "evidence": str(args.evidence_dir)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
