#!/usr/bin/env python3
"""Run a fresh read-only si netlist diagnostic for one placed manifest OA target."""

from __future__ import annotations

import argparse
import json
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "src"))

from codify_virtuoso.cadence.device_reader import read_device
from codify_virtuoso.cadence.netlist import export_symbolic_si_netlist
from codify_virtuoso.cadence.render import connection_term_order, check_netlist_connectivity, read_saved_schematic, validate_manifest
from codify_virtuoso.config import load_project_config
from codify_virtuoso.session import connect_verified


def write_record(path: Path, record: dict[str, object]) -> None:
    path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--raw-run-id", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(f"refusing to overwrite evidence: {args.output}")
    manifest = json.loads(args.manifest.read_text())
    validate_manifest(manifest)
    config = load_project_config(args.config)
    raw_run_dir = config.raw_run_root / args.raw_run_id
    record: dict[str, object] = {
        "status": "running",
        "stage": "connect_verified",
        "input_manifest": str(args.manifest.resolve()),
        "raw_run_dir": str(raw_run_dir),
        "target": {key: manifest[key] for key in ("library", "cell", "view")},
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    write_record(args.output, record)
    try:
        session = connect_verified(config)
        record["bridge"] = session.evidence
        record["stage"] = "saved_oa_readback"
        record["saved_oa"] = read_saved_schematic(session.client, manifest["library"], manifest["cell"])
        term_orders: dict[str, list[str]] = {}
        for inst in manifest["instances"]:
            device = read_device(session.client, inst["lib"], inst["cell"], inst["view"])
            symbol_terms = [str(term["name"]) for term in device["symbol"]["terminals"]]
            term_order = connection_term_order(
                symbol_terms,
                device["cdf"]["spectre"]["term_order"],
                list(inst.get("spectre_term_order", [])),
            )
            if set(term_order) != set(inst["terms"]):
                raise RuntimeError(f"{inst['name']} manifest terminals differ from resolved Spectre term order")
            term_orders[inst["name"]] = term_order
        record["stage"] = "si_netlist"
        exported = export_symbolic_si_netlist(
            session.client,
            manifest["library"],
            manifest["cell"],
            manifest["variables"],
            raw_run_dir,
        )
        connectivity = check_netlist_connectivity(exported.pop("netlist_text"), manifest, term_orders)
        record.update({"status": "verified_si_netlist", "stage": "verified", "export": exported, "connectivity": connectivity})
        write_record(args.output, record)
        print(json.dumps({"status": record["status"], "evidence": str(args.output), "raw_run_dir": str(raw_run_dir)}, indent=2))
        return 0
    except Exception as error:
        record.update({
            "status": "failed",
            "error": {"type": type(error).__name__, "message": str(error), "traceback": traceback.format_exc()},
        })
        write_record(args.output, record)
        print(json.dumps({"status": "failed", "stage": record["stage"], "evidence": str(args.output), "error": str(error)}, indent=2), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
