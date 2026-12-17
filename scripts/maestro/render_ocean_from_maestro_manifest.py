#!/usr/bin/env python3
"""Render one manifest-declared Maestro test as a standalone OCEAN run script."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "src"))

from codify_virtuoso.cadence.maestro_ocean import load_test, render_ocean


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--maestro-manifest", type=Path, required=True)
    parser.add_argument("--test", required=True, help="one test declared by the manifest")
    parser.add_argument("--deck", type=Path, required=True, help="explicit L3 Spectre input.scs for --test")
    parser.add_argument("--results-dir", type=Path, required=True, help="new raw-result directory used by OCEAN")
    parser.add_argument("--output", type=Path, required=True, help="new .ocn file")
    args = parser.parse_args()

    manifest_path, deck = args.maestro_manifest.resolve(), args.deck.resolve()
    output, results_dir = args.output.resolve(), args.results_dir.resolve()
    if output.exists():
        raise FileExistsError("refusing to overwrite OCEAN script: {}".format(output))
    staged_netlist_dir = output.parent / "netlist"
    staged_deck = staged_netlist_dir / "netlist"
    if staged_netlist_dir.exists():
        raise FileExistsError("refusing to overwrite staged OCEAN deck: {}".format(staged_deck))
    manifest, test = load_test(manifest_path, args.test)
    output.parent.mkdir(parents=True, exist_ok=True)
    # OCEAN can rewrite deck-local generated paths, so never execute the L3 source in place.
    # OCEAN requires a file literally named ``netlist`` and may rewrite
    # netlist-local generated paths. Preserve the Maestro export directory.
    shutil.copytree(deck.parent, staged_netlist_dir)
    output.write_text(render_ocean(manifest=manifest, test=test, deck=staged_deck, results_dir=results_dir), encoding="utf-8")
    record = {
        "schema_version": "0.1",
        "source_maestro_manifest": str(manifest_path),
        "source_maestro_manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
        "test": args.test,
        "source_l3_deck": str(deck),
        "source_l3_deck_sha256": hashlib.sha256(deck.read_bytes()).hexdigest(),
        "staged_deck": str(staged_deck),
        "staged_deck_sha256": hashlib.sha256(staged_deck.read_bytes()).hexdigest(),
        "ocean_script": str(output),
        "ocean_script_sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
        "results_dir": str(results_dir),
    }
    record_path = output.with_suffix(output.suffix + ".json")
    record_path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"script": str(output), "record": str(record_path)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
