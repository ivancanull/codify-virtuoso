"""Create one new OA library through the Bridge library API, never reusing a name or path."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .device_reader import require_identifier


def create_oa_library(client: Any, name: str, path: Path, technology_library: str, *, apply: bool) -> dict[str, Any]:
    require_identifier(name, "library")
    require_identifier(technology_library, "technology library")
    if not path.is_absolute():
        raise ValueError("library path must be absolute")
    if path.name != name:
        raise ValueError("library directory name must equal the library name")
    existing = {str(item.name if hasattr(item, "name") else item) for item in client.library.list()}
    if name in existing:
        raise FileExistsError(f"library {name!r} already exists")
    if path.exists():
        raise FileExistsError(f"library directory already exists: {path}")
    if technology_library not in existing:
        raise ValueError(f"technology library {technology_library!r} is not defined")
    if not apply:
        return {"status": "planned", "library": name, "path": str(path), "technology_library": technology_library}
    info = client.library.create(name, str(path), technology_library=technology_library)
    if Path(info.path) != path or info.technology_library != technology_library:
        raise RuntimeError(f"created library does not match the request: {info}")
    return {"status": "created", "library": info.name, "path": info.path, "technology_library": info.technology_library}
