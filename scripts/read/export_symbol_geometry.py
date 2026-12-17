#!/usr/bin/env python3
"""Export read-only geometry for exactly the symbols one manifest or readback uses."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
import json
from pathlib import Path
import sys

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "src"))

from codify_virtuoso.cadence.symbol_geometry import (
    ORIENTATIONS,
    compare_terminal_anchors,
    read_symbol_geometry,
    transform_point,
)
from codify_virtuoso.config import load_project_config
from codify_virtuoso.session import connect_verified


def _masters(source: dict) -> tuple[str, list[dict]]:
    """Return the library and the instance list from a manifest or geometry readback."""
    if source.get("kind") == "schematic_saved_oa_geometry_readback":
        instances = source["geometry"]["instances"]
        return source["target"]["library"], instances
    instances = [
        {"library": item["lib"], "cell": item["cell"], "view": item["view"]}
        for item in source["instances"]
    ]
    return source["library"], instances


def _orientation_probe(client) -> dict:
    """Compare transform_point with Virtuoso dbTransformPoint for every orientation."""
    point, origin = [0.3125, -0.1875], [1.5, -2.0]
    rows = []
    for orientation in ORIENTATIONS:
        skill = (
            f'dbTransformPoint(list({point[0]} {point[1]}) '
            f'list(list({origin[0]} {origin[1]}) "{orientation}"))'
        )
        result = client.execute_skill(skill, timeout=10)
        if result.errors:
            raise RuntimeError(f"orientation probe failed for {orientation}: {result.errors}")
        from virtuoso_bridge.virtuoso.skill_output import parse_sexpr

        observed = [float(value) for value in parse_sexpr(str(result.output))]
        predicted = transform_point(point, origin, orientation)
        error = max(abs(predicted[0] - observed[0]), abs(predicted[1] - observed[1]))
        rows.append({"orientation": orientation, "observed": observed, "predicted": predicted, "error": error})
    return {"status": "pass" if all(row["error"] <= 1e-9 for row in rows) else "fail", "rows": rows}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="schematic manifest or saved geometry readback JSON")
    parser.add_argument("output", type=Path, help="new evidence JSON")
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--cache", type=Path, help="symbol cache root; writes <lib>/<cell>/<view>.json")
    parser.add_argument("--check-anchors", action="store_true", help="compare predicted pins with the readback")
    parser.add_argument("--orientation-probe", action="store_true")
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(f"refusing to overwrite evidence: {args.output}")
    source = json.loads(args.source.read_text(encoding="utf-8"))
    library, instances = _masters(source)
    keys = sorted({(item["library"], item["cell"], item["view"]) for item in instances})
    session = connect_verified(load_project_config(args.config), library_name=library)
    symbols = {}
    for lib, cell, view in keys:
        symbols[f"{lib}/{cell}/{view}"] = read_symbol_geometry(session.client, lib, cell, view)
    if args.cache:
        for key, symbol in symbols.items():
            path = args.cache / f"{key}.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(symbol, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    record = {
        "schema_version": "0.1", "kind": "symbol_geometry_export",
        "captured_at_utc": datetime.now(UTC).isoformat(),
        "source": str(args.source), "bridge": session.evidence,
        "symbols": {key: {"geometry_sha256": value["geometry_sha256"]} for key, value in symbols.items()},
    }
    if args.check_anchors:
        if source.get("kind") != "schematic_saved_oa_geometry_readback":
            raise ValueError("--check-anchors needs a saved geometry readback source")
        record["anchor_check"] = compare_terminal_anchors(
            source["geometry"]["instances"], source["geometry"]["terminal_anchors"], symbols,
        )
    if args.orientation_probe:
        record["orientation_probe"] = _orientation_probe(session.client)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    summary = {"status": "complete", "output": str(args.output), "symbol_count": len(symbols)}
    for gate in ("anchor_check", "orientation_probe"):
        if gate in record:
            summary[gate] = record[gate]["status"]
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
