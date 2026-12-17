#!/usr/bin/env python3
"""Export DC operating point and two-port SP Touchstone data from one explicit history."""

from __future__ import annotations

import argparse
import json
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "src"))

from codify_virtuoso.cadence.maestro_result_export import (
    export_two_port_results,
    load_recorded_history,
    load_raw_output_plan,
    resolve_test_psf_dirs,
)
from codify_virtuoso.config import load_project_config
from codify_virtuoso.session import connect_verified


def write_json(path: Path, value: dict[str, object]) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--run-dir", type=Path, required=True, help="run record naming the Maestro history and results path")
    parser.add_argument("--maestro-manifest", type=Path, required=True, help="source manifest declaring output types")
    parser.add_argument("--output-dir", type=Path, required=True, help="new directory for dc_op.csv, .s2p, and export.json")
    parser.add_argument("--export-id", required=True, help="unique identifier included in the .s2p artifact name")
    parser.add_argument("--reference-impedance-ohm", type=float, required=True, help="Touchstone reference impedance, matching the declared port Z0")
    args = parser.parse_args()
    run_dir = args.run_dir.resolve()
    source_manifest = args.maestro_manifest.resolve()
    output_dir = args.output_dir.resolve()
    record, history, _ = load_recorded_history(run_dir)
    plan = load_raw_output_plan(source_manifest)
    psf_dirs = resolve_test_psf_dirs(record, history, list(plan))
    maestro = record.get("maestro")
    if not isinstance(maestro, dict) or not isinstance(maestro.get("library"), str):
        raise ValueError("completed run has no Maestro library identity")
    if output_dir.exists():
        raise FileExistsError("refusing to overwrite export directory: {}".format(output_dir))
    output_dir.mkdir(parents=True)
    result_record_path = output_dir / "export.json"
    try:
        config = load_project_config(args.config)
        session = connect_verified(config, library_name=maestro["library"])
        artifacts = export_two_port_results(
            session.client, run_id=str(record["run_id"]), history=history, plan=plan,
            psf_dirs=psf_dirs, output_dir=output_dir, export_id=args.export_id,
            reference_impedance_ohm=args.reference_impedance_ohm,
        )
    except Exception as error:
        write_json(result_record_path, {"status": "failed", "history": history, "error": {"type": type(error).__name__, "message": str(error), "traceback": traceback.format_exc()}})
        print(json.dumps({"status": "failed", "export_dir": str(output_dir), "error": str(error)}, indent=2), file=sys.stderr)
        return 1

    manifest_path = run_dir / "manifest.json"
    result_record = {
        "schema_version": "0.2", "status": "exported", "run_id": record.get("run_id"), "history": history,
        "source_run_manifest": str(manifest_path), "source_maestro_manifest": str(source_manifest),
        "export_id": args.export_id, "bridge": session.evidence, "artifacts": artifacts,
    }
    write_json(result_record_path, result_record)
    print(json.dumps({"status": "exported", "history": history, "export_dir": str(output_dir), "artifacts": artifacts}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
