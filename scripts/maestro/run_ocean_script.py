#!/usr/bin/env python3
"""Run one explicit OCEAN script through the configured Cadence CIW."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "src"))

from codify_virtuoso.cadence.ocean_runner import run_ocean_script
from codify_virtuoso.config import load_project_config
from codify_virtuoso.session import connect_verified


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--script", type=Path, required=True)
    parser.add_argument("--record", type=Path, required=True, help="new JSON execution record")
    args = parser.parse_args()
    script, record_path = args.script.resolve(), args.record.resolve()
    if record_path.exists():
        raise FileExistsError("refusing to overwrite OCEAN run record: {}".format(record_path))
    record_path.parent.mkdir(parents=True, exist_ok=True)
    staged = record_path.with_name("ciw-" + script.name)
    record: dict[str, object] = {
        "status": "running",
        "script": str(script),
        "script_sha256": hashlib.sha256(script.read_bytes()).hexdigest(),
        "ciw_staged_script": str(staged),
    }
    try:
        session = connect_verified(load_project_config(args.config))
        record["bridge"] = session.evidence
        record["ciw_output"] = run_ocean_script(session.client, script, staged)
        record["ciw_staged_script_sha256"] = hashlib.sha256(staged.read_bytes()).hexdigest()
        record["status"] = "completed"
    except Exception as error:
        record["status"] = "failed"
        record["error"] = {"type": type(error).__name__, "message": str(error), "traceback": traceback.format_exc()}
        record_path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        raise
    record_path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": record["status"], "record": str(record_path)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
