#!/usr/bin/env python3
"""Capture an explicit OA PDK inventory and FET/BJT symbol catalog.

The script performs L2, read-only OA inspection. It never writes a cellview,
starts a Virtuoso process, or copies protected model content.
"""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
from typing import Any, Iterable

from virtuoso_bridge import VirtuosoClient
from virtuoso_bridge.env import set_runtime_env_file
from virtuoso_bridge.profile import resolve_profile
from virtuoso_bridge.virtuoso.ops import q
from virtuoso_bridge.virtuoso.response import response_fields
from virtuoso_bridge.virtuoso.skill_output import is_single_complete_skill_list, parse_sexpr


SCHEMA_VERSION = "1.0"
VERIFICATION_LEVEL = "L2"
SCANNER_PATH = Path(__file__).resolve()


def _utc_now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _json_bytes(document: dict[str, Any]) -> bytes:
    return (json.dumps(document, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _scanner_identity() -> dict[str, str]:
    return {"path": str(SCANNER_PATH), "sha256": _sha256_bytes(SCANNER_PATH.read_bytes())}


def _write_json(path: Path, document: dict[str, Any], *, overwrite: bool) -> tuple[Path, str]:
    path = path.resolve()
    if path.exists() and not overwrite:
        raise FileExistsError(f"refusing to overwrite capture: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    content = _json_bytes(document)
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(content)
        os.replace(temporary_path, path)
    except BaseException:
        temporary_path.unlink(missing_ok=True)
        raise
    return path, _sha256_bytes(content)


def _cell_inventory_skill(library: str) -> str:
    return f'''
let((vbLib vbRows vbViews)
  vbLib = ddGetObj({q(library)})
  if(!vbLib
    then list("error" "libraryNotFound")
    else progn(
      vbRows = nil
      foreach(vbCell vbLib~>cells
        vbViews = nil
        foreach(vbView vbCell~>views
          vbViews = cons(vbView~>name vbViews))
        vbRows = cons(list(vbCell~>name reverse(vbViews)) vbRows))
      list("ok" reverse(vbRows)))))
'''.strip()


def _read_record(client: Any, skill: str, operation: str) -> list[Any]:
    response = client.execute_skill(skill, timeout=60)
    errors, status, output = response_fields(response)
    if errors:
        raise RuntimeError(f"{operation} SKILL error: {errors[0]}")
    status_value = getattr(status, "value", status)
    if status_value is not None and str(status_value).lower() not in {"success", "ok"}:
        raise RuntimeError(f"{operation} failed: {output or status_value}")
    text = (output or "").strip()
    if not is_single_complete_skill_list(text):
        raise RuntimeError(f"{operation} returned malformed structured output")
    record = parse_sexpr(text)
    if not isinstance(record, list) or not record or not isinstance(record[0], str):
        raise RuntimeError(f"{operation} returned malformed structured output")
    return record


def read_cell_inventory(client: Any, library: str) -> list[dict[str, Any]]:
    record = _read_record(client, _cell_inventory_skill(library), f"enumerate {library} cells")
    if record[0] == "error" and len(record) > 1 and record[1] == "libraryNotFound":
        raise RuntimeError(f"library {library!r} is not visible in the selected CIW")
    if record[0] != "ok" or len(record) != 2 or not isinstance(record[1], list):
        raise RuntimeError(f"enumerate {library} cells returned malformed cell records")
    cells: list[dict[str, Any]] = []
    for item in record[1]:
        if (
            not isinstance(item, list)
            or len(item) != 2
            or not isinstance(item[0], str)
            or not isinstance(item[1], list)
            or any(not isinstance(view, str) for view in item[1])
        ):
            raise RuntimeError(f"enumerate {library} cells returned malformed cell record")
        cells.append({"name": item[0], "views": sorted(item[1])})
    return sorted(cells, key=lambda item: item["name"])


def select_devices(
    cells: Iterable[dict[str, Any]], fet_patterns: Iterable[str], bjt_patterns: Iterable[str]
) -> dict[str, list[dict[str, Any]]]:
    rules = [("fet", pattern, re.compile(pattern, re.IGNORECASE)) for pattern in fet_patterns]
    rules.extend(("bjt", pattern, re.compile(pattern, re.IGNORECASE)) for pattern in bjt_patterns)
    selected = {"fet": [], "bjt": []}
    for cell in cells:
        families = {family for family, _, expression in rules if expression.search(cell["name"])}
        if len(families) > 1:
            raise ValueError(f"device classification overlap for {cell['name']!r}: {sorted(families)}")
        if families:
            selected[families.pop()].append(cell)
    return selected


def _read_symbol_interface(client: Any, library: str, cell: dict[str, Any]) -> dict[str, Any]:
    if "symbol" not in cell["views"]:
        return {"status": "missing_symbol_view"}
    try:
        data = client.symbol.read_ports(library, cell["name"], view="symbol", timeout=60)
    except Exception as error:
        return {"status": "read_failed", "error": str(error)}
    return {
        "status": "read_saved_symbol",
        "terminals": [
            {"name": term["name"], "direction": term["direction"], "num_bits": term["numBits"]}
            for term in data["terms"]
        ],
        "pin_order": data["pinOrder"],
        "port_order": data["portOrder"],
        "term_order": data["termOrder"],
    }


def _view_counts(cells: Iterable[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for cell in cells:
        for view in cell["views"]:
            counts[view] = counts.get(view, 0) + 1
    return dict(sorted(counts.items()))


def _ensure_probe(client: Any) -> None:
    response = client.execute_skill("1+2", timeout=15)
    errors, status, output = response_fields(response)
    status_value = getattr(status, "value", status)
    if errors or (status_value is not None and str(status_value).lower() not in {"success", "ok"}):
        detail = errors[0] if errors else (output or status_value)
        raise RuntimeError(f"bridge arithmetic probe failed: {detail}")
    if (output or "").strip().strip('"') != "3":
        raise RuntimeError(f"bridge arithmetic probe expected 3, got {output!r}")


def build_capture(
    client: Any,
    *,
    library: str,
    expected_technology: str,
    pdk_version: str,
    beol_stack: str,
    fet_patterns: list[str],
    bjt_patterns: list[str],
    capture_time_utc: str,
    bridge_profile: str | None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    _ensure_probe(client)
    library_info = client.library.get(library, timeout=30)
    if library_info.technology_library != expected_technology:
        raise RuntimeError(
            f"library {library!r} technology binding is {library_info.technology_library!r}, "
            f"expected {expected_technology!r}"
        )
    cells = read_cell_inventory(client, library)
    selected = select_devices(cells, fet_patterns, bjt_patterns)
    pdk = {
        "library": library_info.name,
        "oa_read_path": library_info.path,
        "technology_binding": library_info.technology_library,
        "version": pdk_version,
        "beol_stack": beol_stack,
    }
    scanner = _scanner_identity()
    inventory = {
        "schema_version": SCHEMA_VERSION,
        "status": "captured",
        "verification_level": VERIFICATION_LEVEL,
        "captured_at_utc": capture_time_utc,
        "source": {
            "method": "headless read-only Virtuoso OA enumeration",
            "bridge_profile": bridge_profile,
            "selection": "explicit library identity",
            "scanner": scanner,
        },
        "pdk": pdk,
        "capture_software": scanner,
        "inventory": {"cell_count": len(cells), "view_counts": _view_counts(cells), "cells": cells},
        "limitations": [
            "No protected PDK model contents were read or copied.",
            "This is a saved-OA inventory; it does not qualify electrical behavior.",
        ],
    }
    devices: dict[str, list[dict[str, Any]]] = {"fets": [], "bjts": []}
    failures: list[dict[str, str]] = []
    for family, output_key in (("fet", "fets"), ("bjt", "bjts")):
        for cell in selected[family]:
            symbol = _read_symbol_interface(client, library, cell)
            devices[output_key].append(
                {"library": library, "cell": cell["name"], "views": cell["views"], "symbol": symbol}
            )
            if symbol["status"] != "read_saved_symbol":
                failures.append({"family": family, "cell": cell["name"], "status": symbol["status"]})
    catalog = {
        "schema_version": SCHEMA_VERSION,
        "status": "partial" if failures else "captured",
        "verification_level": VERIFICATION_LEVEL,
        "captured_at_utc": capture_time_utc,
        "pdk": pdk,
        "capture_software": scanner,
        "selection_rules": [
            *({"family": "fet", "cell_name_regex": pattern} for pattern in fet_patterns),
            *({"family": "bjt", "cell_name_regex": pattern} for pattern in bjt_patterns),
        ],
        "devices": devices,
        "counts": {"fets": len(devices["fets"]), "bjts": len(devices["bjts"])},
        "read_failures": failures,
        "limitations": [
            "Device family selection is based on explicit cell-name regular expressions.",
            "Saved symbol terminal interfaces are not electrical characterization.",
            "No protected PDK model contents or CDF base-cell parameters were copied.",
        ],
    }
    return inventory, catalog


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bridge-env", type=Path, required=True)
    parser.add_argument("--library", required=True)
    parser.add_argument("--expected-technology", required=True)
    parser.add_argument("--pdk-version", required=True)
    parser.add_argument("--beol-stack", required=True)
    parser.add_argument("--fet-regex", action="append", required=True)
    parser.add_argument("--bjt-regex", action="append", required=True)
    parser.add_argument("--inventory-output", type=Path, required=True)
    parser.add_argument("--devices-output", type=Path, required=True)
    parser.add_argument("--overwrite", action="store_true")
    return parser


def main() -> int:
    args = _parser().parse_args()
    if args.inventory_output.resolve() == args.devices_output.resolve():
        raise SystemExit("inventory and devices outputs must be distinct")
    if not args.bridge_env.is_file():
        raise SystemExit(f"bridge environment does not exist: {args.bridge_env}")
    try:
        for pattern in args.fet_regex + args.bjt_regex:
            re.compile(pattern)
    except re.error as error:
        raise SystemExit(f"invalid device regex: {error}") from error
    set_runtime_env_file(args.bridge_env)
    profile = resolve_profile()
    client = VirtuosoClient.from_env(profile=profile, log_to_ciw=False)
    inventory, catalog = build_capture(
        client,
        library=args.library,
        expected_technology=args.expected_technology,
        pdk_version=args.pdk_version,
        beol_stack=args.beol_stack,
        fet_patterns=args.fet_regex,
        bjt_patterns=args.bjt_regex,
        capture_time_utc=_utc_now(),
        bridge_profile=profile,
    )
    inventory_path, inventory_hash = _write_json(args.inventory_output, inventory, overwrite=args.overwrite)
    catalog["inventory"] = {"path": str(inventory_path), "sha256": inventory_hash}
    devices_path, _ = _write_json(args.devices_output, catalog, overwrite=args.overwrite)
    print(json.dumps({
        "status": catalog["status"],
        "inventory": str(inventory_path),
        "inventory_sha256": inventory_hash,
        "devices": str(devices_path),
        "counts": catalog["counts"],
    }, sort_keys=True))
    return 0 if catalog["status"] == "captured" else 1


if __name__ == "__main__":
    raise SystemExit(main())
