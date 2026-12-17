"""Run one explicit OCEAN script through an already verified Cadence CIW."""

from __future__ import annotations

from pathlib import Path
from typing import Any


def stage_ciw_ocean_script(script_path: Path, staged_path: Path) -> Path:
    """Derive an exit-free copy because ``exit()`` terminates the shared CIW."""
    source = script_path.read_text(encoding="utf-8")
    lines = source.splitlines()
    while lines and not lines[-1].strip():
        lines.pop()
    if not lines or lines[-1].strip() != "exit()":
        raise ValueError("OCEAN script must end with exit(): {}".format(script_path))
    staged_path.parent.mkdir(parents=True, exist_ok=True)
    staged_path.write_text("\n".join(lines[:-1]) + "\n", encoding="utf-8")
    return staged_path


def run_ocean_script(client: Any, script_path: Path, staged_path: Path) -> str:
    """Load the explicit CIW-safe derived script; it owns simulation actions."""
    staged = stage_ciw_ocean_script(script_path, staged_path)
    escaped = str(staged).replace("\\", "\\\\").replace('"', '\\"')
    result = client.execute_skill('load("{}")'.format(escaped), timeout=600)
    errors = getattr(result, "errors", None)
    if errors:
        raise RuntimeError("OCEAN script execution failed: {}".format(errors))
    return str(getattr(result, "output", "") or "").strip()
