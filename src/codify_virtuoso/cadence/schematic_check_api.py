"""Discover documented Cadence APIs for schematic-check diagnostics."""

from __future__ import annotations

from typing import Any


def discover_schematic_check_apis(client: Any) -> dict[str, list[dict[str, str]]]:
    """Return documented candidates; callers must inspect them before use."""
    queries = ("schCheck", "marker", "warning")
    return {
        query: [
            {
                "name": str(item["name"]),
                "syntax": str(item["syntax"]),
                "description": str(item["description"]),
                "source_file": str(item["source_file"]),
            }
            for item in client.find_skill(query, include_desc=True, limit=50)
        ]
        for query in queries
    }
