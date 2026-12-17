#!/usr/bin/env python3
"""Run one explicit temporary-variable coordinate from a saved Maestro view."""

from __future__ import annotations

import argparse
import json
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "src"))

from codify_virtuoso.cadence.maestro_common import maestro_view_exists
from codify_virtuoso.cadence.maestro_coordinate_runner import run_maestro_coordinate, validate_coordinate
from codify_virtuoso.config import load_project_config
from codify_virtuoso.run_workspace import initialize_run
from codify_virtuoso.session import connect_verified


def parse_sets(items: list[str]) -> dict[str, str]:
    values: dict[str, str] = {}
    for item in items:
        if "=" not in item:
            raise ValueError("--set must use NAME=VALUE")
        name, value = item.split("=", 1)
        if name in values:
            raise ValueError("duplicate --set variable: {}".format(name))
        values[name] = value
    validate_coordinate(values)
    return values


def write_json(path: Path, value: dict[str, object]) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def validate_protocol(
    protocol_path: Path, library: str, cell: str, view: str, variables: dict[str, str]
) -> dict[str, object]:
    raw = json.loads(protocol_path.read_text(encoding="utf-8"))
    maestro = raw.get("maestro")
    coordinate = raw.get("coordinate")
    if not isinstance(maestro, dict) or not isinstance(coordinate, dict):
        raise ValueError("protocol requires maestro and coordinate objects")
    if (
        maestro.get("library") != library
        or maestro.get("cell") != cell
        or maestro.get("view", "maestro") != view
    ):
        raise ValueError("protocol Maestro identity does not match command")
    allowed = coordinate.get("allowed_variables")
    excluded = coordinate.get("excluded_variables", {})
    if not isinstance(allowed, dict) or not isinstance(excluded, dict):
        raise ValueError("protocol coordinate variables are invalid")
    forbidden = sorted(set(variables) & set(excluded))
    unknown = sorted(set(variables) - set(allowed))
    if forbidden:
        raise ValueError("coordinate contains excluded variables: {}".format(forbidden))
    if unknown:
        raise ValueError("coordinate contains undeclared variables: {}".format(unknown))
    return raw


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--library", required=True)
    parser.add_argument("--cell", required=True)
    parser.add_argument("--view", default="maestro")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--protocol", type=Path)
    parser.add_argument("--set", action="append", default=[], metavar="NAME=VALUE")
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if not args.view:
        parser.error("--view must be nonempty")
    variables = parse_sets(args.set)
    protocol: dict[str, object] | None = None
    if args.protocol is not None:
        protocol = validate_protocol(args.protocol, args.library, args.cell, args.view, variables)
    if not args.apply:
        print(json.dumps({"status": "validated_dry_run", "maestro": {"library": args.library, "cell": args.cell, "view": args.view}, "coordinate": variables, "scope": "all_enabled_tests"}, indent=2))
        return 0

    config = load_project_config(args.config)
    workspace = initialize_run(config, run_id=args.run_id)
    record_path = workspace.run_dir / "manifest.json"
    record: dict[str, object] = {
        "schema_version": "0.1",
        "status": "running",
        "stage": "connect_verified",
        "run_id": workspace.run_id,
        "maestro": {"library": args.library, "cell": args.cell, "view": args.view},
        "coordinate_requested": variables,
        "protocol": str(args.protocol) if args.protocol else None,
        "testbench": protocol.get("testbench") if protocol else None,
        "dut": protocol.get("dut") if protocol else None,
        "scope": "all_enabled_tests",
        "timeout_seconds": args.timeout,
        "saved_view_mutation": "temporary in-memory variables only; runner restores values and closes save=False",
    }
    write_json(record_path, record)
    try:
        verified = connect_verified(config, library_name=args.library)
        record["bridge"] = verified.evidence
        if not maestro_view_exists(verified.client, args.library, args.cell, view=args.view):
            raise FileNotFoundError("saved Maestro view does not exist: {}/{}/{}".format(args.library, args.cell, args.view))
        record["stage"] = "run_coordinate"
        record["execution"] = run_maestro_coordinate(verified.client, args.library, args.cell, variables, view=args.view, timeout=args.timeout)
        record["status"] = "l4_completed" if record["execution"]["status"] == "completed" else "l4_partial_failure"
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
