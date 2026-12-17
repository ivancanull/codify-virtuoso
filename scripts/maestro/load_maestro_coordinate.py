#!/usr/bin/env python3
"""Load one coordinate into a saved Maestro view and optionally open it on screen."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "src"))

from codify_virtuoso.cadence.maestro_coordinate_load import load_coordinate
from codify_virtuoso.cadence.maestro_multi_analysis import load_manifest, maestro_view_exists
from codify_virtuoso.config import load_project_config
from codify_virtuoso.run_workspace import initialize_run
from codify_virtuoso.session import connect_verified


def write_json(path: Path, value: dict[str, object]) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def select_coordinate(path: Path, coordinate_id: str) -> dict[str, str]:
    """Read one coordinate from a `spectre_coordinate_set_v1` document."""
    document = json.loads(path.read_text(encoding="utf-8"))

    if document.get("kind") != "spectre_coordinate_set_v1":
        raise ValueError("coordinates must be a spectre_coordinate_set_v1 document")

    for coordinate in document["coordinates"]:
        if coordinate["coordinate_id"] == coordinate_id:
            return dict(coordinate["overrides"])

    available = [c["coordinate_id"] for c in document["coordinates"]]
    raise ValueError("{!r} is not in {}; available: {}".format(coordinate_id, path, available))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, help="the multi-analysis Maestro manifest owning the view")
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--coordinates", type=Path, required=True, help="a spectre_coordinate_set_v1 document")
    parser.add_argument("--coordinate-id", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--open-gui", action="store_true",
                        help="open a GUI window and leave it open, rather than a background session")
    parser.add_argument("--no-save", action="store_true",
                        help="set the coordinate in the session without persisting it into the saved view")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    manifest = load_manifest(args.manifest)
    overrides = select_coordinate(args.coordinates, args.coordinate_id)

    if not args.apply:
        print(json.dumps({"status": "validated_dry_run", "maestro": manifest["maestro"],
                          "coordinate_id": args.coordinate_id, "overrides": overrides,
                          "switch_view_list": manifest.get("switch_view_list")}, indent=2))
        return 0

    config = load_project_config(args.config)
    workspace = initialize_run(config, run_id=args.run_id)
    snapshot = workspace.run_dir / "inputs" / "maestro_manifest.json"
    snapshot.parent.mkdir()
    snapshot.write_bytes(args.manifest.read_bytes())
    record_path = workspace.run_dir / "manifest.json"
    record: dict[str, object] = {
        "schema_version": "0.1", "status": "running", "stage": "connect_verified",
        "run_id": workspace.run_id,
        "input_manifest": str(args.manifest.resolve()), "input_snapshot": str(snapshot),
        "manifest_sha256": hashlib.sha256(args.manifest.read_bytes()).hexdigest(),
        "coordinates": str(args.coordinates.resolve()),
        "coordinate_id": args.coordinate_id, "overrides": overrides,
        "maestro": manifest["maestro"],
        "limitation": (
            "Sets design variables on the declared view and verifies every one by readback. "
            "It asserts, but never sets, the switch view list, and it runs no simulation."
        ),
    }
    write_json(record_path, record)

    try:
        session = connect_verified(config, library_name=manifest["oa"]["library"])
        record["bridge"] = session.evidence
        maestro = manifest["maestro"]
        if not maestro_view_exists(session.client, maestro["library"], maestro["cell"], view=maestro["view"]):
            raise FileNotFoundError("manifest-owned Maestro view does not exist")
        record["stage"] = "load_coordinate"
        record["loaded"] = load_coordinate(
            session.client, manifest, overrides,
            open_gui=args.open_gui, save=not args.no_save,
        )
        record["status"] = "l2_maestro_coordinate_loaded"
        record["stage"] = "complete"
    except Exception as error:
        record["status"] = "failed"
        record["error"] = {"type": type(error).__name__, "message": str(error),
                           "traceback": traceback.format_exc()}
        write_json(record_path, record)
        print(json.dumps({"status": "failed", "evidence": str(workspace.run_dir),
                          "error": str(error)}, indent=2), file=sys.stderr)
        return 1

    write_json(record_path, record)
    print(json.dumps({"status": record["status"], "evidence": str(workspace.run_dir),
                      "coordinate_id": args.coordinate_id,
                      "loaded": record["loaded"]}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
