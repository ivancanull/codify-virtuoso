"""Bounded, read-only recovery of a foreign-PDK OA schematic."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from .render import read_saved_schematic


def _canonical_path(value: str | Path) -> str:
    return os.path.realpath(os.fspath(value))


def read_foreign_schematic(
    client: Any, alias: str, expected_library_path: str | Path, cell: str
) -> dict[str, Any]:
    """Read topology only after proving a unique alias resolves to the source OA path.

    The alias must already exist in the independently started Cadence session.
    This helper never creates a library, binds technology, saves OA, netlists, or simulates.
    """
    info = client.library.get(alias)
    expected = _canonical_path(expected_library_path)
    observed = _canonical_path(info.path)
    if observed != expected:
        raise RuntimeError(
            "foreign OA alias path mismatch: "
            f"alias {alias!r} resolved to {observed!r}, expected {expected!r}"
        )
    return {
        "status": "partial_readonly",
        "foreign_oa": {
            "read_alias": info.name,
            "physical_library_path": observed,
            "technology_binding_observed": info.technology_library,
            "technology_loaded": False,
        },
        **read_saved_schematic(client, alias, cell),
        "unresolved": [
            "foreign PDK CDF and model semantics were intentionally not loaded",
            "technology layers, netlisting, and simulation are outside this read-only workflow",
        ],
    }
