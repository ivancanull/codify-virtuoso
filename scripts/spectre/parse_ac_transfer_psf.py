#!/usr/bin/env python3
"""Extract one measured complex AC transfer from an explicit PSF-ASCII root."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "src"))

from codify_virtuoso.cadence.spectre_ac_transfer_parser import run_ac_transfer_extraction


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-manifest", type=Path, required=True)
    parser.add_argument("--psf-root", type=Path, required=True)
    parser.add_argument("--spec", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args(argv)

    try:
        record = run_ac_transfer_extraction(
            source_manifest=args.source_manifest,
            psf_root=args.psf_root,
            spec_path=args.spec,
            output_dir=args.output_dir,
            cli_path=Path(__file__),
        )
    except Exception as error:
        print(
            json.dumps(
                {"status": "failed", "error": {"type": type(error).__name__, "message": str(error)}},
                indent=2,
            ),
            file=sys.stderr,
        )
        return 1

    summary = {
        "status": record["status"],
        "manifest": str(args.output_dir.resolve() / "manifest.json"),
    }
    stream = sys.stdout if record["status"] == "completed" else sys.stderr
    print(json.dumps(summary, indent=2), file=stream)
    return 0 if record["status"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
