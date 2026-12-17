"""Locate Codify repository resources without a fixed sibling-directory layout.

A consuming design project must not hard-code a relative path such as
``../codify-virtuoso``. It resolves the checkout through this module instead,
so the same project configuration works on another machine.
"""

from __future__ import annotations

import os
from pathlib import Path


ROOT_ENV = "CODIFY_ROOT"

_REPO_MARKERS = ("scripts", "src/codify_virtuoso")


def repo_root() -> Path:
    """Return the Codify checkout that owns the workflow CLI tree.

    Resolution order is the explicit ``CODIFY_ROOT`` environment variable
    first, then the checkout containing this package. An editable install
    keeps the second path valid; a plain wheel install does not ship
    ``scripts/`` and therefore requires the environment variable.
    """
    declared = os.environ.get(ROOT_ENV)
    if declared:
        candidate = Path(declared).expanduser().resolve()
        if not _is_repo(candidate):
            raise FileNotFoundError(f"{ROOT_ENV} does not name a Codify checkout: {candidate}")
        return candidate

    candidate = Path(__file__).resolve().parents[2]
    if _is_repo(candidate):
        return candidate

    raise FileNotFoundError(
        "codify_virtuoso is installed without its workflow script tree; "
        f"set {ROOT_ENV} to the Codify checkout, or reinstall it as an editable install"
    )


def scripts_root() -> Path:
    """Return the directory that owns every versioned workflow command."""
    return repo_root() / "scripts"


def script(relative: str) -> Path:
    """Resolve one workflow CLI, rejecting any path outside the script tree."""
    root = scripts_root()
    resolved = (root / relative).resolve()
    if root not in resolved.parents:
        raise ValueError(f"script path escapes the Codify script tree: {relative}")
    if not resolved.is_file():
        raise FileNotFoundError(f"Codify script does not exist: {resolved}")
    return resolved


def _is_repo(path: Path) -> bool:
    return all((path / marker).exists() for marker in _REPO_MARKERS)
