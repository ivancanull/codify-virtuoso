#!/usr/bin/env python3
"""Write a read-only cell/view inventory for explicitly named OA libraries.

Run this script with the existing Virtuoso Bridge virtual environment. It only
reads library metadata; it never opens a cellview for write. Optionally verify
an explicitly supplied library-to-technology binding.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "src"))

from codify_virtuoso.config import load_project_config
from codify_virtuoso.cadence.library_reader import (
    read_library,
    require_technology_binding,
)
from codify_virtuoso.session import connect_verified

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True, help="project TOML configuration")
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument(
        "--library",
        action="append",
        help="explicit OA library to inventory; repeat for multiple libraries",
    )
    selection.add_argument(
        "--all-loaded",
        action="store_true",
        help="inventory every library currently returned by the verified Virtuoso CIW",
    )
    parser.add_argument(
        "--require-technology-binding",
        action="append",
        default=[],
        metavar="LIBRARY=TECHNOLOGY",
        help="optional expected technology binding for one requested library; repeat as needed",
    )
    parser.add_argument("--output", type=Path, required=True, help="new JSON inventory path")
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(f"refusing to overwrite existing inventory: {args.output}")

    config = load_project_config(args.config)
    session = connect_verified(config)
    requested_libraries = (
        sorted(session.client.library.list())
        if args.all_loaded
        else list(dict.fromkeys(args.library))
    )
    binding_checks: dict[str, str] = {}
    for value in args.require_technology_binding:
        library, separator, technology = value.partition("=")
        if not separator or not library or not technology:
            parser.error("--require-technology-binding must be LIBRARY=TECHNOLOGY")
        if library not in requested_libraries:
            parser.error(f"binding check names an unrequested library: {library}")
        binding_checks[library] = technology

    libraries = [read_library(session.client, library) for library in requested_libraries]
    by_name = {str(item["name"]): item for item in libraries}
    observed_binding_checks: list[dict[str, str]] = []
    for library, expected in binding_checks.items():
        item = by_name[library]
        require_technology_binding(item, expected)
        observed_binding_checks.append(
            {
                "library": library,
                "expected": expected,
                "observed": str(item["technology_library"]),
            }
        )

    inventory = {
        "schema_version": "0.1",
        "captured_at_utc": datetime.now(UTC).isoformat(),
        "bridge": session.evidence,
        "library_selection": "all_loaded" if args.all_loaded else "explicit",
        "requested_libraries": requested_libraries,
        "technology_binding_checks": observed_binding_checks,
        "libraries": libraries,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(inventory, indent=2, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
