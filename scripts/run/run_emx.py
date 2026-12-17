#!/usr/bin/env python3
"""Execute or preview an EMX extraction from an explicit JSON input."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from codify_virtuoso.cadence.emx_run import build_command, memory_watchdog, run_emx


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.dry_run:
        soft_limit = memory_watchdog()["soft_limit_mib"]
        print(json.dumps(build_command(json.loads(args.input.read_text()), soft_limit_mib=soft_limit), indent=2))
        return 0
    return run_emx(args.input)


if __name__ == "__main__":
    raise SystemExit(main())
