"""Delete one explicit OA cellview and prove it is gone."""

from __future__ import annotations

from typing import Any

from .device_reader import require_identifier
from .maestro_common import maestro_sessions_on_view


def delete_view_skill(library: str, cell: str, view: str) -> str:
    """Build the narrow Cadence operation used by the replacement workflow."""
    library = require_identifier(library, "library")
    cell = require_identifier(cell, "cell")
    view = require_identifier(view, "view")
    return f'''let((target)
  target = ddGetObj("{library}" "{cell}" "{view}")
  unless(target error("OA view not found: {library}/{cell}/{view}"))
  unless(ddDeleteObj(target) error("OA view delete failed: {library}/{cell}/{view}"))
  t)'''


def view_exists_skill(library: str, cell: str, view: str) -> str:
    """Return a deterministic Boolean for an explicit OA cellview identity."""
    library = require_identifier(library, "library")
    cell = require_identifier(cell, "cell")
    view = require_identifier(view, "view")
    return f'if(ddGetObj("{library}" "{cell}" "{view}") "t" "nil")'


def delete_view(client: Any, library: str, cell: str, view: str) -> dict[str, object]:
    """Delete an existing cellview and reject an ambiguous postcondition."""
    exists = client.execute_skill(view_exists_skill(library, cell, view), timeout=30)
    if getattr(exists, "errors", None):
        raise RuntimeError(f"OA view lookup failed: {exists.errors}")
    if str(getattr(exists, "output", "")).strip().strip('"') != "t":
        raise FileNotFoundError(f"OA view does not exist: {library}/{cell}/{view}")

    held = maestro_sessions_on_view(client, library, cell, view=view)
    if held:
        # Deleting under an open session leaves files it still holds: an empty, unreadable view.
        raise RuntimeError("Maestro session(s) hold {}/{}/{}; close them before deleting: {}".format(
            library, cell, view, [entry["session"] for entry in held]))

    deleted = client.execute_skill(delete_view_skill(library, cell, view), timeout=60)
    if getattr(deleted, "errors", None):
        raise RuntimeError(f"OA view delete failed: {deleted.errors}")

    remaining = client.execute_skill(view_exists_skill(library, cell, view), timeout=30)
    if getattr(remaining, "errors", None):
        raise RuntimeError(f"OA view post-delete lookup failed: {remaining.errors}")
    if str(getattr(remaining, "output", "")).strip().strip('"') != "nil":
        raise RuntimeError(f"OA view remains after delete: {library}/{cell}/{view}")
    return {"status": "deleted", "target": {"library": library, "cell": cell, "view": view}}
