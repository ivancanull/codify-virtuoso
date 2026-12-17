"""Site- and PDK-specific names that must never appear in this repository.

The names themselves are private, so they are not written here: set
RELEASE_DENYLIST to a file with one case-insensitive substring per line
(lines starting with # are comments). Without it these checks use only the
generic patterns below.
"""

from __future__ import annotations

import os
from pathlib import Path

GENERIC = ("/home/", "private_pdk", "process_name")


def private_patterns() -> tuple[str, ...]:
    path = os.environ.get("RELEASE_DENYLIST")
    if not path or not Path(path).is_file():
        return ()
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    return tuple(line.strip() for line in lines if line.strip() and not line.startswith("#"))
