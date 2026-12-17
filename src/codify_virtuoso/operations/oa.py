"""OA library operations: bind the project library and copy explicitly declared source cellviews into it."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from ..cadence.library_clone import CellViewCopy, bind_and_copy_cellviews
from ..config import ProjectConfig
from ..session import connect_verified
from ..workspace.project import Workspace
from . import OperationFailed, write_json


def parse_copy(value: str) -> CellViewCopy:
    """CELL:VIEW:VIEW_TYPE, optionally with a fourth TARGET_CELL field.

    The fourth field is what a copy inside one library needs: the same layout
    or schematic serving a second cell.
    """
    fields = value.split(":")
    if len(fields) not in (3, 4) or not all(field for field in fields):
        raise ValueError("--copy must be CELL:VIEW:VIEW_TYPE[:TARGET_CELL]")
    cell, view, view_type = fields[:3]
    target_cell = fields[3] if len(fields) == 4 else None
    return CellViewCopy(cell=cell, view=view, view_type=view_type, target_cell=target_cell)


def plan_copy(config: ProjectConfig, *, source_library: str, copies: list[CellViewCopy], output: Path) -> dict[str, object]:
    return {"source_library": source_library, "target_library": config.library.name,
            "technology_library": config.installed_technology_library,
            "requested_copies": [copy.__dict__ for copy in copies], "output": str(Workspace.fresh(output)),
            "steps": ["connect_verified", "bind_and_copy_cellviews"]}


def copy_cellviews(config: ProjectConfig, *, source_library: str, copies: list[CellViewCopy],
                   output: Path) -> dict[str, object]:
    """Bind the project library (fresh) and copy each declared view without overwrite; one evidence JSON."""
    Workspace.fresh(output)
    record: dict[str, object] = {
        "schema_version": "0.1",
        "status": "running",
        "started_at_utc": datetime.now(UTC).isoformat(),
        "source_library": source_library,
        "target_library": config.library.name,
        "requested_copies": [copy.__dict__ for copy in copies],
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    write_json(output, record)
    try:
        session = connect_verified(config, library_name=config.library.name)
        record["bridge"] = session.evidence
        record["migration"] = bind_and_copy_cellviews(
            session.client,
            source_library=source_library,
            target_library=config.library.name,
            technology_library=config.installed_technology_library,
            copies=copies,
        )
        record["status"] = "completed"
    except Exception as error:
        record["status"] = "failed"
        record["error"] = f"{type(error).__name__}: {error}"
        raise OperationFailed({"status": "failed", "stage": "copy", "evidence": str(output),
                               "error": record["error"]}) from error
    except BaseException as error:   # an interrupt is recorded too, then propagates
        record["status"] = "failed"
        record["error"] = f"{type(error).__name__}: {error}"
        raise
    finally:
        record["finished_at_utc"] = datetime.now(UTC).isoformat()
        write_json(output, record)
    return {"status": record["status"], "evidence": str(output)}
