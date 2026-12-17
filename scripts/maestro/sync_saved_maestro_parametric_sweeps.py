#!/usr/bin/env python3
"""Synchronize explicitly declared parametric sweeps into one saved Maestro view."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "src"))

from codify_virtuoso.cadence.maestro_multi_analysis import (
    load_manifest,
    maestro_view_exists,
    sync_saved_parametric_sweeps,
)
from codify_virtuoso.config import load_project_config
from codify_virtuoso.run_workspace import initialize_run
from codify_virtuoso.session import connect_verified


def write_json(path: Path, value: dict[str, object]) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    manifest = load_manifest(args.manifest)
    declared = {
        test["name"]: test["parametric_sweep"]
        for test in manifest["tests"]
        if test.get("parametric_sweep") is not None
    }
    if not declared:
        raise ValueError("manifest declares no parametric sweeps")
    if not args.apply:
        print(json.dumps({"status": "validated_dry_run", "maestro": manifest["maestro"], "parametric_sweeps": declared}, indent=2))
        return 0

    config = load_project_config(args.config)
    workspace = initialize_run(config, run_id=args.run_id)
    snapshot = workspace.run_dir / "inputs" / "maestro_manifest.json"
    snapshot.parent.mkdir()
    snapshot.write_bytes(args.manifest.read_bytes())
    record_path = workspace.run_dir / "manifest.json"
    record: dict[str, object] = {
        "schema_version": "0.1", "status": "running", "stage": "connect_verified", "run_id": workspace.run_id,
        "input_manifest": str(args.manifest.resolve()), "input_snapshot": str(snapshot),
        "manifest_sha256": hashlib.sha256(args.manifest.read_bytes()).hexdigest(),
        "maestro": manifest["maestro"], "parametric_sweeps": declared,
        "limitation": "Updates only declared Maestro test sweeps; it does not modify schematic, analyses, outputs, corners, or run simulation.",
    }
    write_json(record_path, record)
    try:
        session = connect_verified(config, library_name=manifest["oa"]["library"])
        record["bridge"] = session.evidence
        maestro = manifest["maestro"]
        if not maestro_view_exists(session.client, maestro["library"], maestro["cell"], view=maestro.get("view", "maestro")):
            raise FileNotFoundError("manifest-owned Maestro view does not exist")
        record["stage"] = "sync_parametric_sweeps"
        record["applied"] = sync_saved_parametric_sweeps(session.client, manifest)
        record["status"] = "l2_maestro_sweep_synchronized"
        record["stage"] = "complete"
    except Exception as error:
        record["status"] = "failed"
        record["error"] = {"type": type(error).__name__, "message": str(error), "traceback": traceback.format_exc()}
        write_json(record_path, record)
        print(json.dumps({"status": "failed", "evidence": str(workspace.run_dir), "error": str(error)}, indent=2), file=sys.stderr)
        return 1
    write_json(record_path, record)
    print(json.dumps({"status": record["status"], "evidence": str(workspace.run_dir)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
