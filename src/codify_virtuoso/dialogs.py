"""Name a Virtuoso dialog that blocks the CIW, read-only, never answering it.

A modal window (a save prompt, a Layout XL warning, "Change Edit Mode", an
overwrite question) stops every SKILL request until someone answers it, so an
automatic flow just waits until it times out. Codify never presses a button on
such a window: in a shared Virtuoso it may be the user's, and a wrong answer
can lose edits. Instead it

1. learns the CIW process ID while the CIW still answers (the Bridge daemon
   proves it in its handshake, no SKILL) and keeps it in memory on that
   connection only, because the handshake itself may stall once a dialog
   holds the CIW; nothing is written to disk;
2. when a request times out or the Bridge reports a busy lane, inspects that
   process's X11 windows (read-only, through Bridge's ``dialogs.inspect``) and
   puts the blocking window's title in the error, with what to do next.

The check costs nothing on a request that succeeds. It runs on the GUI host,
locally or over Bridge's SSH runner, and needs no tool- or PDK-specific setup.
"""

from __future__ import annotations

import re
from typing import Any

# Failures that a dialog holding the CIW can cause. A SKILL error with a
# message from Virtuoso means the CIW answered, so it is not looked at.
_STALL = re.compile(r"timeout|timed out|busy|poisoned|resync|connection (reset|refused|closed)|socket error",
                    re.IGNORECASE)


def remember(client: Any, timeout: float = 3) -> bool:
    """Learn the CIW PID while the CIW answers. Kept in memory on this connection only.

    Uses Bridge's ``dialogs.remember_pid``: the PID is bound to the connected
    endpoint and dropped when the endpoint changes or the process is gone. It
    is never written to disk, so a restarted Virtuoso cannot leave a stale or
    reused process ID behind.
    """
    dialogs = getattr(client, "dialogs", None)
    if dialogs is None or not hasattr(dialogs, "remember_pid"):
        return False
    try:
        return bool(dialogs.remember_pid(timeout=timeout))
    except Exception:  # noqa: BLE001 - an older daemon without identity: no check, no harm
        return False


def inspect(client: Any, timeout: float = 10) -> dict[str, Any]:
    """Read-only inspection of the CIW's windows: status clear, blocked or indeterminate.

    Takes the PID learned on this connection, or asks the daemon's handshake
    (no SKILL) when none is known yet. Never sends SKILL, never presses anything.
    """
    dialogs = getattr(client, "dialogs", None)
    if dialogs is None or not hasattr(dialogs, "probe"):
        return {"status": "indeterminate", "dialogs": [], "diagnostics": ["this Bridge has no dialog inspection"]}
    try:
        report = dialogs.probe(timeout=timeout)
    except Exception as error:  # noqa: BLE001 - inspection failure is "unknown", never "clear"
        return {"status": "indeterminate", "dialogs": [], "diagnostics": [f"{type(error).__name__}: {error}"]}
    if report is None:
        return {"status": "indeterminate", "dialogs": [],
                "diagnostics": ["the CIW process could not be identified on this connection"]}
    return report.model_dump() if hasattr(report, "model_dump") else dict(report)


def describe(report: dict[str, Any]) -> str:
    """One readable line for an error message or a status command."""
    status = report.get("status")
    pid = (report.get("target") or {}).get("pid")
    if status == "clear":
        return f"Virtuoso (process {pid}) has no blocking dialog."
    if status == "blocked":
        names = ", ".join(f"'{d.get('title') or 'untitled'}' (window {d.get('window_id', '?')})"
                          for d in report.get("dialogs") or [])
        return (f"Virtuoso (process {pid}) is waiting on a dialog: {names}. Answer it in Virtuoso; "
                "codify pressed nothing. The interrupted request may or may not have run: "
                "check its result before running it again.")
    reasons = "; ".join(report.get("diagnostics") or []) or "no reason given"
    return f"Could not tell whether a dialog blocks Virtuoso: {reasons}"


def watch(client: Any) -> Any:
    """Make a stalled request name the dialog that blocks it. Returns the client."""
    if getattr(client, "_codify_dialog_watch", False) or getattr(client, "dialogs", None) is None:
        return client
    original = client.execute_skill

    def execute_skill(skill_code, *args, **kwargs):
        result = original(skill_code, *args, **kwargs)
        errors = list(getattr(result, "errors", None) or [])
        if getattr(result, "ok", True) or not any(_STALL.search(str(e)) for e in errors):
            return result
        report = inspect(client, timeout=8)
        if report.get("status") != "clear":
            result.errors = [describe(report), *errors]
        metadata = getattr(result, "metadata", None)
        if isinstance(metadata, dict):
            metadata["codify_dialog_check"] = report
        return result

    client.execute_skill = execute_skill
    client._codify_dialog_watch = True
    return client
