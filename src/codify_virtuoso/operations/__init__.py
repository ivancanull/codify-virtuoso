"""Library-level operations behind the `codify` commands; task Python may call them directly.

Each operation writes its own evidence record and returns a compact summary. On failure it keeps
the failed record and raises OperationFailed carrying the summary to report.
"""

from __future__ import annotations

import json
from pathlib import Path
import traceback


class OperationFailed(RuntimeError):
    def __init__(self, summary: dict[str, object]) -> None:
        super().__init__(str(summary.get("error")))
        self.summary = summary


def write_json(path: Path, value: dict[str, object]) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def error_record(error: BaseException) -> dict[str, str]:
    return {"type": type(error).__name__, "message": str(error), "traceback": traceback.format_exc()}
