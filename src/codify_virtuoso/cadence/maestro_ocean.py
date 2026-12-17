"""Render one manifest-declared Maestro test as a standalone OCEAN script."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


def load_test(manifest_path: Path, test_name: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """Load one declared test without reading GUI state."""
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for test in manifest.get("tests", []):
        if test.get("name") == test_name:
            return manifest, test
    raise ValueError("test {!r} is not declared by {}".format(test_name, manifest_path))


def _quote(value: str) -> str:
    return '"{}"'.format(value.replace("\\", "\\\\").replace('"', '\\"'))


def _option(value: object) -> str:
    if value is True:
        return "t"
    if value is False:
        return "nil"
    if value is None:
        return "nil"
    return _quote(str(value))


def ocean_analysis_options(analysis: dict[str, Any]) -> list[tuple[str, object]]:
    """Translate manifest analysis facts into OCEAN analysis arguments."""
    name = analysis["name"]
    options = analysis["options"]
    if name == "ac":
        return [(field, options[field]) for field in ("start", "stop", "dec") if field in options]
    if name == "dc":
        return []
    return list(options.items())


def _analysis_value(value: object) -> str:
    """Keep OCEAN numeric options numeric while preserving unit-bearing values."""
    if isinstance(value, str) and re.fullmatch(r"[+-]?\d+(?:\.\d+)?", value):
        return value
    return _option(value)


def render_ocean(
    *,
    manifest: dict[str, Any],
    test: dict[str, Any],
    deck: Path,
    results_dir: Path,
) -> str:
    """Render OCEAN setup and run commands for one exported Spectre deck."""
    analysis = test["analysis"]
    variables = {**manifest["variables"], **test["variables"]}
    lines = [
        "; Generated from a Maestro manifest and its explicit L3 Spectre deck.",
        "; Run with: ocean -restore {}".format(_quote("<this-file>")),
        "simulator('spectre)",
        "design({})".format(_quote(str(deck))),
        "resultsDir({})".format(_quote(str(results_dir))),
    ]
    for name, value in sorted(variables.items()):
        if name != "TEMP":
            lines.append("desVar({} {})".format(_quote(name), _quote(value)))
    if "TEMP" in variables:
        lines.append("temp({})".format(_quote(variables["TEMP"])))
    options = " ".join("?{} {}".format(key, _analysis_value(value)) for key, value in ocean_analysis_options(analysis))
    analysis_line = "analysis('{}{})".format(analysis["name"], " " + options if options else "")
    lines.extend([
        analysis_line,
        "run()",
        "exit()",
        "",
    ])
    return "\n".join(lines)
