#!/usr/bin/env python3
"""Export saved Maestro tests as independent, audited, editable Spectre decks."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "src"))

from codify_virtuoso.cadence.maestro_batch_export import build_batch_spectre_record, materialize_batch_decks
from codify_virtuoso.cadence.maestro_multi_analysis import (
    export_readback_test_netlist,
    export_test_netlist,
    load_manifest,
    maestro_view_exists,
    selected_readback_export_test,
    selected_test,
    validate_readback_export_contract,
)
from codify_virtuoso.cadence.maestro_readback import (
    assert_setup_matches_readback,
    export_contract_from_readback,
    load_readback_manifest,
    read_saved_maestro_setup,
)
from codify_virtuoso.config import load_project_config
from codify_virtuoso.run_workspace import initialize_run
from codify_virtuoso.session import connect_verified


def write_json(path: Path, value: dict[str, object]) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, nargs="?", help="creation manifest (use only before a saved-view readback exists)")
    parser.add_argument(
        "--readback-manifest",
        type=Path,
        help="immutable saved-setup readback; its derived contract is the only task input",
    )
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--run-id", required=True, help="fresh external run identity")
    parser.add_argument("--test", action="append", help="test to export; repeat for a subset (default: every declared test)")
    parser.add_argument("--apply", action="store_true", help="export decks; otherwise validate only")
    args = parser.parse_args()

    if (args.manifest is None) == (args.readback_manifest is None):
        parser.error("provide exactly one of the creation manifest or --readback-manifest")
    readback = None
    if args.readback_manifest is not None:
        readback = load_readback_manifest(args.readback_manifest)
        manifest = export_contract_from_readback(readback, set(args.test) if args.test else None)
        validate_readback_export_contract(manifest)
        select_test = selected_readback_export_test
        export_test = export_readback_test_netlist
        input_kind = "saved_maestro_readback"
    else:
        manifest = load_manifest(args.manifest)
        select_test = selected_test
        export_test = export_test_netlist
        input_kind = "creation_manifest"
    requested_names = args.test or [test["name"] for test in manifest["tests"]]
    if len(requested_names) != len(set(requested_names)):
        raise ValueError("each --test may be specified only once")
    tests = [select_test(manifest, name) for name in requested_names]
    if not args.apply:
        print(
            json.dumps(
                {
                    "status": "validated_dry_run",
                    "maestro": manifest["maestro"],
                    "tests": [test["name"] for test in tests],
                    "input_kind": input_kind,
                    "batch_execution": "not_started",
                },
                indent=2,
            )
        )
        return 0

    config = load_project_config(args.config)
    workspace = initialize_run(config, run_id=args.run_id)
    input_dir = workspace.run_dir / "inputs"
    input_dir.mkdir()
    if readback is not None:
        snapshot = input_dir / "readback-manifest.json"
        snapshot.write_bytes(args.readback_manifest.read_bytes())
    else:
        snapshot = input_dir / "maestro_manifest.json"
        snapshot.write_bytes(args.manifest.read_bytes())
    record_path = workspace.run_dir / "manifest.json"
    record: dict[str, object] = {
        "schema_version": "0.1",
        "status": "running",
        "stage": "connect_verified",
        "run_id": workspace.run_id,
        "input_kind": input_kind,
        "input_snapshot": str(snapshot),
        "input_sha256": hashlib.sha256(snapshot.read_bytes()).hexdigest(),
        "maestro": manifest["maestro"],
        "tests": {test["name"]: {"analysis": test["analysis"]["name"], "status": "pending"} for test in tests},
        "limitation": "Exports and audits independent Maestro-derived test decks only; it does not execute Maestro or standalone Spectre.",
    }
    if readback is not None:
        record["input_readback_manifest"] = str(args.readback_manifest.resolve())
        record["readback_manifest_sha256"] = hashlib.sha256(args.readback_manifest.read_bytes()).hexdigest()
    else:
        record["input_manifest"] = str(args.manifest.resolve())
        record["manifest_sha256"] = hashlib.sha256(args.manifest.read_bytes()).hexdigest()
    write_json(record_path, record)
    try:
        session = connect_verified(config, library_name=manifest["maestro"]["library"])
        record["bridge"] = session.evidence
        maestro = manifest["maestro"]
        if not maestro_view_exists(session.client, maestro["library"], maestro["cell"], view=maestro.get("view", "maestro")):
            raise FileNotFoundError("manifest-owned Maestro view does not exist")
        if readback is not None:
            maestro_session = session.client.maestro.open_session(maestro["library"], maestro["cell"], view=maestro.get("view", "maestro"))
            try:
                current_setup = read_saved_maestro_setup(
                    session.client, maestro["library"], maestro["cell"], session=maestro_session, view=maestro.get("view", "maestro")
                )
            finally:
                session.client.maestro.close_session(maestro_session)
            assert_setup_matches_readback(readback, current_setup)
            record["readback_verification"] = {"status": "matched", "setup_sha256": readback["setup_sha256"]}
        record["stage"] = "export_test_netlists"
        batch_records: dict[str, str] = {}
        for test in tests:
            test_name = test["name"]
            exported = export_test(session.client, manifest, test_name, workspace.run_dir / "outputs" / test_name)
            deck = Path(exported["deck"])
            decks = materialize_batch_decks(run_dir=workspace.run_dir, source_deck=deck, execution_id=test_name)
            batch = build_batch_spectre_record(
                run_dir=workspace.run_dir,
                decks=decks,
                maestro=maestro,
                test_name=test_name,
                analysis_name=test["analysis"]["name"],
                outputs=test["outputs"],
                deck_check=exported["deck_check"],
                parametric_sweep=test.get("parametric_sweep"),
            )
            batch_path = workspace.run_dir / "outputs" / test_name / "batch-spectre.json"
            batch_path.parent.mkdir(exist_ok=True)
            write_json(batch_path, batch)
            record["tests"][test_name] = {
                "analysis": test["analysis"]["name"],
                "status": "l3_batch_ready",
                "export": {
                    **exported,
                    "deck_sha256": hashlib.sha256(deck.read_bytes()).hexdigest(),
                    "batch_record": str(batch_path),
                    "batch_execution": batch["batch_execution"],
                },
            }
            batch_records[test_name] = str(batch_path)
        (workspace.run_dir / "logs").mkdir(exist_ok=True)
        record["status"] = "l3_batch_ready"
        record["stage"] = "complete"
    except Exception as error:
        record["status"] = "failed"
        record["error"] = {"type": type(error).__name__, "message": str(error), "traceback": traceback.format_exc()}
        write_json(record_path, record)
        print(json.dumps({"status": "failed", "evidence": str(workspace.run_dir), "error": str(error)}, indent=2), file=sys.stderr)
        return 1
    write_json(record_path, record)
    print(json.dumps({"status": record["status"], "evidence": str(workspace.run_dir), "batch_records": batch_records}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
