#!/usr/bin/env python3
"""Create one immutable external run from the configured reusable inventory."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "src"))

from codify_virtuoso.config import load_project_config
from codify_virtuoso.run_workspace import initialize_run


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--config", type=Path, required=True)
    args = parser.parse_args()
    workspace = initialize_run(
        load_project_config(args.config),
        run_id=args.run_id,
    )
    print(
        json.dumps(
            {
                "status": "ready",
                "run_dir": str(workspace.run_dir),
                "cell_index": str(workspace.run_dir / "cell-index.json"),
                "inventory": str(workspace.inventory_path),
                "local_mapping": str(workspace.registry_record),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
