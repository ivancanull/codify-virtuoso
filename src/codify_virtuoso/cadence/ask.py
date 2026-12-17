"""Ask Claude: a layout-window button that hands the user's selection and note to a running Claude Code session.

F9 (or Claude > Ask Claude...) in a layout window writes one temporary request JSON into <root>/inbox and
runs `codify ask send` in the background. `send` delivers a short message to the session that ran
`codify ask attach` last, through that session's local messaging socket (Claude Code cross-session
messaging: an auth line, then one user message line). An idle session starts a new turn on delivery.
Without an attached or live session the request stays in the inbox. Nothing here edits a design.
"""

from __future__ import annotations

from datetime import UTC, datetime
import fnmatch
import json
import os
from pathlib import Path
import shlex
import socket
import sys
from typing import Any

from ..config import AskConfig


SKILL_FILE = Path(__file__).with_name("ask_claude.il")
LAYOUT_SKILL_FILE = Path(__file__).with_name("ask_layout.il")
SEVERITIES = ("error", "warn", "info", "ok")
KINDS = ("box", "polygon", "line", "point")
SESSION_FILE = "session.json"
ROUTES_DIR = "routes"
SOCKET_ENV = "CLAUDE_CODE_MESSAGING_SOCKET"
TOKEN_ENV = "CLAUDE_CODE_MESSAGING_TOKEN"
SESSION_ENV = "CLAUDE_CODE_SESSION_ID"


class NoSession(RuntimeError):
    """No attached Claude session, or its socket is gone."""


def inbox(ask: AskConfig) -> Path:
    return ask.root / "inbox"


def pending(ask: AskConfig) -> list[str]:
    folder = inbox(ask)
    return sorted(str(path) for path in folder.glob("*.json")) if folder.is_dir() else []


# ---- the attached session ------------------------------------------------------------------------


def _write_private(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w") as handle:
        json.dump(record, handle, indent=2)
    os.chmod(path, 0o600)


def attach(ask: AskConfig, environ: dict[str, str] | None = None,
           cells: list[str] | None = None) -> dict[str, object]:
    """Record the calling Claude Code session's socket and token (owner-only file) as an F9 target.

    Without `cells` the session becomes the default target. With `cells` (fnmatch patterns on
    "CELL/VIEW", e.g. "BIAS_CELL/*") it gets only requests from matching cellviews, and the default
    target keeps everything else; re-attaching the same session replaces its patterns.
    """
    environ = dict(os.environ if environ is None else environ)
    if not environ.get(SOCKET_ENV):
        raise NoSession(f"{SOCKET_ENV} is not set: run `codify ask attach` from inside the Claude Code session")
    record = {
        "socket": environ[SOCKET_ENV],
        "token": environ.get(TOKEN_ENV, ""),
        "session_id": environ.get(SESSION_ENV, ""),
        "attached_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    if cells:
        record["cells"] = list(cells)
        name = record["session_id"] or Path(record["socket"]).stem
        path = ask.root / ROUTES_DIR / f"{name}.json"
    else:
        path = ask.root / SESSION_FILE
    _write_private(path, record)
    return {"status": "attached", "session_id": record["session_id"], "socket": record["socket"],
            "cells": record.get("cells", "default"), "session_file": str(path), "pending": pending(ask)}


def attached_session(ask: AskConfig) -> dict[str, str]:
    path = ask.root / SESSION_FILE
    if not path.is_file():
        raise NoSession(f"no attached session: {path} does not exist (run `codify ask attach` in the session)")
    record = json.loads(path.read_text())
    if not Path(record["socket"]).exists():
        raise NoSession(f"the attached session's socket is gone: {record['socket']}")
    return record


def routed_session(ask: AskConfig, request: dict) -> dict | None:
    """The live cell-routed session whose most specific pattern matches the request's CELL/VIEW, if any."""
    folder = ask.root / ROUTES_DIR
    target = f"{request.get('cell', '')}/{request.get('view', '')}"
    best = None
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        record = json.loads(path.read_text())
        if not Path(record["socket"]).exists():
            continue
        hits = [p for p in record.get("cells", []) if fnmatch.fnmatchcase(target, p) or
                fnmatch.fnmatchcase(target, p + "/*")]
        if hits and (best is None or max(map(len, hits)) > best[0]):
            best = (max(map(len, hits)), record)
    return best[1] if best else None


# ---- delivery ------------------------------------------------------------------------------------


def message_text(request: dict, request_path: Path) -> str:
    """What the session sees: where, what is selected, the note, and the file with the full selection."""
    edits = ", UNSAVED edits" if request.get("unsaved_edits") else ""
    in_place = f", editing in place {request['edit_cellview']}" if request.get("edit_in_place") else ""
    kinds: dict[str, int] = {}
    for item in request.get("selected", []):
        kinds[item.get("type", "?")] = kinds.get(item.get("type", "?"), 0) + 1
    selection = ", ".join(f"{count} {kind}" for kind, count in sorted(kinds.items())) or "nothing selected"
    note = str(request.get("note", "")).strip() or "(no note)"
    return (f"[Ask Claude from Virtuoso] {request['library']}/{request['cell']}/{request['view']} "
            f"(window {request['window']}, mode {request['mode']}{edits}{in_place}); "
            f"selected: {selection}.\n{cursor_text(request)}{look_section(request)}Note: {note}\n"
            f"Request file (full selection, visible box, everything under the cursor): {request_path}")


def _hit_text(hit: dict) -> str:
    where = hit.get("path") or "top"
    what = f"{hit.get('layer')}/{hit.get('purpose')}" if hit.get("layer") else hit.get("type", "?")
    if hit.get("type") in ("inst", "mosaic"):
        what = f"{hit.get('type')} of {hit.get('master', '?')}"
    elif hit.get("master"):
        where += f" ({'/'.join(hit['master'].split('/')[1:])})"
    net = f" net {hit['net']}" if hit.get("net") else ""
    box = hit.get("bbox")
    size = f" {box[1][0] - box[0][0]:.3f} x {box[1][1] - box[0][1]:.3f}" if box else ""
    return f"{where}: {what}{net}{size}"


def cursor_text(request: dict, shown: int = 4) -> str:
    """The F9 cursor point and the most specific shapes under it (smallest first), one line each."""
    cursor = request.get("cursor")
    if not cursor:
        return ""
    x, y = cursor["top"]
    edit = cursor.get("edit")
    at = f"Cursor at ({x:.3f}, {y:.3f})"
    if request.get("edit_in_place") and edit:
        at += f", in the edit cell ({edit[0]:.3f}, {edit[1]:.3f})"
    hits = list(dict.fromkeys(_hit_text(hit) for hit in request.get("under_cursor") or []))
    if not hits:
        return at + "; nothing under it.\n"
    more = f" (+{len(hits) - shown} larger)" if len(hits) > shown else ""
    return at + "; under it, smallest first" + more + ":\n" + "".join(
        f"  - {line}\n" for line in hits[:shown])


def look_section(request: dict) -> str:
    """The exact geometry around the cursor (arrays, grids, free strips, gaps, slivers, jogs), when the
    request carries it; never fails the delivery."""
    look = request.get("look")
    cursor = request.get("cursor") or {}
    if not look:
        return ""
    try:
        from .ask_layout import Region, look_text
        point = cursor.get("edit") if request.get("edit_in_place") else cursor.get("top")
        return "Geometry around the cursor (edit-cell coordinates):\n" + look_text(
            Region.from_json(look), tuple(point) if point else None) + "\n"
    except Exception as error:   # a report problem must not stop the request
        return f"(geometry report unavailable: {type(error).__name__}: {error})\n"


def deliver(session: dict[str, str], text: str, timeout: float = 5.0) -> None:
    lines = [{"type": "auth", "token": session.get("token", "")},
             {"type": "user", "message": {"role": "user", "content": text}}]
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(timeout)
        try:
            connection.connect(session["socket"])
        except OSError as error:
            raise NoSession(f"cannot connect to the attached session: {error}") from error
        connection.sendall("".join(json.dumps(line) + "\n" for line in lines).encode())
        connection.shutdown(socket.SHUT_WR)
        connection.recv(4096)  # wait for the session to close the connection: the message was read


def send(ask: AskConfig, request_path: Path) -> dict[str, object]:
    request = json.loads(request_path.read_text())
    session = routed_session(ask, request) or attached_session(ask)
    deliver(session, message_text(request, request_path))
    return {"status": "delivered", "session_id": session.get("session_id", ""),
            "routed_by": session.get("cells", "default"), "request": str(request_path)}


# ---- the Virtuoso side ---------------------------------------------------------------------------


def skill_string(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def send_command(workspace_root: Path) -> str:
    """The command Virtuoso runs after F9 (the request path is appended): this interpreter's codify."""
    codify = Path(sys.executable).with_name("codify")
    return f"{shlex.quote(str(codify))} --workspace {shlex.quote(str(workspace_root))} ask send"


def install_skill(ask: AskConfig, send_command: str) -> str:
    """Load the SKILL file (idempotent) and install the menu trigger, open-window menus and the key."""
    return (f"progn(load({skill_string(str(SKILL_FILE))}) load({skill_string(str(LAYOUT_SKILL_FILE))}) "
            f"askClaudeInstall({skill_string(str(inbox(ask)))} {skill_string(ask.bind_key)} "
            f"{skill_string(send_command)}))")


def install(client: Any, ask: AskConfig, send_command: str) -> dict[str, object]:
    inbox(ask).mkdir(parents=True, exist_ok=True)
    result = client.execute_skill(install_skill(ask, send_command), timeout=60)
    if getattr(result, "errors", None):
        raise RuntimeError(f"Ask Claude install failed: {result.errors}")
    fields = str(getattr(result, "output", "")).strip().strip('"').split("|")
    if len(fields) != 4 or fields[0] != "installed":
        raise RuntimeError(f"unexpected Ask Claude install output: {getattr(result, 'output', '')!r}")
    if (fields[2], fields[3]) != (ask.bind_key, str(inbox(ask))):
        raise RuntimeError(f"Ask Claude readback mismatch: key {fields[2]!r}, inbox {fields[3]!r}")
    return {"status": "installed", "menus_added": int(fields[1]), "bind_key": fields[2], "inbox": fields[3],
            "send_command": send_command, "skill_file": str(SKILL_FILE)}


def _coords(coords) -> str:
    if isinstance(coords[0], (int, float)):
        return f"list({float(coords[0]):.4f} {float(coords[1]):.4f})"
    return "list(" + " ".join(_coords(point) for point in coords) + ")"


def _item(item: dict) -> str:
    if item.get("severity") not in SEVERITIES or item.get("kind") not in KINDS:
        raise ValueError(f"highlight item needs severity in {SEVERITIES} and kind in {KINDS}: {item}")
    return (f"list({skill_string(item['severity'])} {skill_string(item['kind'])} "
            f"{_coords(item['coords'])} {skill_string(str(item.get('label', '')))})")


def highlight_skill(window: int, items: list[dict], label_height: float = 1.0,
                    png: Path | None = None) -> str:
    """Replace the window's Ask Claude highlights with these items; optionally export the view to a PNG."""
    body = (f"askClaudeShow({int(window)} list({' '.join(_item(item) for item in items)}) "
            f"{float(label_height):.3f})")
    if png is not None:
        body += (f" hiExportImage(?fileName {skill_string(str(png))} ?window window({int(window)}) "
                 f"?exportRegion 'viewBBox)")
    return f"progn(unless(fboundp('askClaudeShow) load({skill_string(str(SKILL_FILE))})) {body})"


def clear_skill(window: int) -> str:
    return f"when(fboundp('askClaudeClear) askClaudeClear(window({int(window)})))"
