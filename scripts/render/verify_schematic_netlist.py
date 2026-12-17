#!/usr/bin/env python3
"""Verify an existing Spectre connectivity netlist against one placed manifest."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "src"))

from codify_virtuoso.cadence.render import check_netlist_connectivity, validate_manifest


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("netlist", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--processing-revision", required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(f"refusing to overwrite evidence: {args.output}")
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    validate_manifest(manifest)
    term_orders = {}
    for instance in manifest["instances"]:
        order = instance.get("spectre_term_order")
        if not isinstance(order, list):
            raise ValueError(f"{instance['name']} requires spectre_term_order for offline netlist verification")
        term_orders[instance["name"]] = order
    connectivity = check_netlist_connectivity(
        args.netlist.read_text(encoding="utf-8", errors="replace"), manifest, term_orders
    )
    record = {
        "schema_version": "0.1",
        "kind": "schematic_netlist_connectivity_verification",
        "status": "verified",
        "target": {key: manifest[key] for key in ("library", "cell", "view")},
        "manifest": str(args.manifest.resolve()),
        "manifest_sha256": _sha256(args.manifest),
        "netlist": str(args.netlist.resolve()),
        "netlist_sha256": _sha256(args.netlist),
        "processing_code": {
            "revision": args.processing_revision,
            "script": str(Path(__file__).resolve()),
            "script_sha256": _sha256(Path(__file__)),
        },
        "concrete_instance_count": len(connectivity),
        "connectivity": connectivity,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": "verified", "evidence": str(args.output), "concrete_instance_count": len(connectivity)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
