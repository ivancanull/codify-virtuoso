#!/usr/bin/env python3
"""Export and compare one source/readable schematic pair through OA and L3."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "src"))

from codify_virtuoso.cadence.electrical_fingerprint import (
    compare_fingerprints,
    netlist_fingerprint,
    oa_fingerprint,
    parse_spectre_instance_bodies,
    resolve_spectre_term_orders,
    symbol_interface,
)
from codify_virtuoso.cadence.render import check_netlist_connectivity, read_saved_schematic
from codify_virtuoso.config import load_project_config
from codify_virtuoso.session import connect_verified


def _write(path: Path, value: dict[str, object]) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _export(
    client: object,
    manifest: dict[str, object],
    term_orders: dict[str, list[str]],
    destination: Path,
) -> dict[str, object]:
    exported = client.schematic.export_netlist(manifest["library"], manifest["cell"], destination)
    netlist_path = Path(exported["input_file"])
    text = netlist_path.read_text(encoding="utf-8", errors="replace")
    connectivity = check_netlist_connectivity(text, manifest, term_orders)
    bodies = parse_spectre_instance_bodies(text)
    return {
        "input_file": str(netlist_path),
        "input_sha256": _sha256(netlist_path),
        "connectivity": connectivity,
        "fingerprint": netlist_fingerprint(manifest, connectivity, term_orders, bodies),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-manifest", type=Path, required=True)
    parser.add_argument("--readable-manifest", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--evidence-dir", type=Path, required=True)
    parser.add_argument("--compare-symbol", action="store_true")
    args = parser.parse_args()
    if args.evidence_dir.exists():
        raise FileExistsError(f"refusing to overwrite evidence: {args.evidence_dir}")
    args.evidence_dir.mkdir(parents=True)
    source_manifest = json.loads(args.source_manifest.read_text(encoding="utf-8"))
    readable_manifest = json.loads(args.readable_manifest.read_text(encoding="utf-8"))
    record: dict[str, object] = {
        "status": "running",
        "verification_level": "L3_export_no_simulation",
        "source_manifest": str(args.source_manifest.resolve()),
        "source_manifest_sha256": _sha256(args.source_manifest),
        "readable_manifest": str(args.readable_manifest.resolve()),
        "readable_manifest_sha256": _sha256(args.readable_manifest),
        "source_target": {key: source_manifest[key] for key in ("library", "cell", "view")},
        "readable_target": {key: readable_manifest[key] for key in ("library", "cell", "view")},
    }
    record_path = args.evidence_dir / "manifest.json"
    _write(record_path, record)
    try:
        session = connect_verified(load_project_config(args.config))
        record["bridge"] = session.evidence
        source_orders = resolve_spectre_term_orders(session.client, source_manifest)
        readable_orders = resolve_spectre_term_orders(session.client, readable_manifest)
        record["spectre_term_orders"] = {"source": source_orders, "readable": readable_orders}
        source_saved = read_saved_schematic(
            session.client, source_manifest["library"], source_manifest["cell"]
        )
        readable_saved = read_saved_schematic(
            session.client, readable_manifest["library"], readable_manifest["cell"]
        )
        source_oa = oa_fingerprint(source_saved, source_orders, source_manifest)
        readable_oa = oa_fingerprint(readable_saved, readable_orders, readable_manifest)
        oa_comparison = compare_fingerprints(source_oa, readable_oa)
        record["oa"] = {
            "source_fingerprint": source_oa,
            "readable_fingerprint": readable_oa,
            "comparison": oa_comparison,
        }
        if oa_comparison["status"] != "equal":
            raise RuntimeError("source and readable saved-OA fingerprints differ")

        if args.compare_symbol:
            source_symbol = symbol_interface(
                session.client.symbol.read_ports(source_manifest["library"], source_manifest["cell"])
            )
            readable_symbol = symbol_interface(
                session.client.symbol.read_ports(readable_manifest["library"], readable_manifest["cell"])
            )
            symbol_comparison = compare_fingerprints(source_symbol, readable_symbol)
            record["symbol"] = {
                "source_interface": source_symbol,
                "readable_interface": readable_symbol,
                "comparison": symbol_comparison,
            }
            if symbol_comparison["status"] != "equal":
                raise RuntimeError("source and readable symbol interfaces differ")

        source_export = _export(
            session.client, source_manifest, source_orders, args.evidence_dir / "source" / "netlist"
        )
        readable_export = _export(
            session.client, readable_manifest, readable_orders, args.evidence_dir / "readable" / "netlist"
        )
        netlist_comparison = compare_fingerprints(
            source_export["fingerprint"], readable_export["fingerprint"]
        )
        record["l3"] = {
            "source": source_export,
            "readable": readable_export,
            "comparison": netlist_comparison,
        }
        if netlist_comparison["status"] != "equal":
            raise RuntimeError("source and readable exported-netlist fingerprints differ")
        record["status"] = "verified_equal"
        _write(record_path, record)
    except Exception as error:
        record["status"] = "failed"
        record["error"] = {
            "type": type(error).__name__,
            "message": str(error),
            "traceback": traceback.format_exc(),
        }
        _write(record_path, record)
        print(json.dumps({"status": "failed", "evidence": str(args.evidence_dir), "error": str(error)}, indent=2), file=sys.stderr)
        return 1
    print(json.dumps({"status": "verified_equal", "evidence": str(args.evidence_dir)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
