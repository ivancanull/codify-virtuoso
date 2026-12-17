from __future__ import annotations

import json
import os
from pathlib import Path
import socket
import stat
import threading
from types import SimpleNamespace

import pytest

from codify_virtuoso.cadence import ask
from codify_virtuoso.cli import main
from codify_virtuoso.config import AskConfig, load_project_config

from test_config_session import _config_text


REQUEST = {
    "schema": "ask-claude-request/1", "id": "120000_00001", "window": 405,
    "library": "LIB", "cell": "CELL", "view": "layout", "mode": "a", "unsaved_edits": True,
    "edit_cellview": "LIB/CELL/layout", "edit_in_place": False, "visible_box": [[0, 0], [10, 10]],
    "selected_count": 2, "selected": [{"type": "path"}, {"type": "rect"}], "note": "move this leg",
}


def _receiver(path: Path) -> tuple[threading.Thread, list[str]]:
    """A stand-in for a Claude Code session inbox: reads every line, then closes."""
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(str(path))
    server.listen(1)
    received: list[str] = []

    def serve() -> None:
        connection, _ = server.accept()
        data = b""
        while chunk := connection.recv(4096):
            data += chunk
        received.extend(data.decode().splitlines())
        connection.close()
        server.close()

    thread = threading.Thread(target=serve)
    thread.start()
    return thread, received


def test_ask_section_is_optional_and_parsed(tmp_path: Path) -> None:
    config_path = tmp_path / "project.toml"
    config_path.write_text(_config_text())
    assert load_project_config(config_path).ask is None

    config_path.write_text(_config_text() + '\n[ask]\nroot = "/runs/ask"\nload_on_connect = true\n')
    assert load_project_config(config_path).ask == AskConfig(Path("/runs/ask"), "<Key>F9", True)


def test_ask_section_rejects_relative_root(tmp_path: Path) -> None:
    config_path = tmp_path / "project.toml"
    config_path.write_text(_config_text() + '\n[ask]\nroot = "runs/ask"\n')
    with pytest.raises(ValueError, match="ask.root"):
        load_project_config(config_path)


def test_attach_writes_an_owner_only_session_file(tmp_path: Path) -> None:
    config = AskConfig(tmp_path / "ask")
    result = ask.attach(config, {ask.SOCKET_ENV: "/run/s.sock", ask.TOKEN_ENV: "secret", ask.SESSION_ENV: "abc"})
    path = Path(result["session_file"])
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert json.loads(path.read_text())["token"] == "secret"
    assert "secret" not in json.dumps(result)


def test_attach_outside_a_session_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ask.NoSession, match="inside the Claude Code session"):
        ask.attach(AskConfig(tmp_path), {})


def test_send_delivers_auth_then_one_user_message(tmp_path: Path) -> None:
    config = AskConfig(tmp_path / "ask")
    sock = tmp_path / "s.sock"
    thread, received = _receiver(sock)
    ask.attach(config, {ask.SOCKET_ENV: str(sock), ask.TOKEN_ENV: "tok"})
    request = tmp_path / "r.json"
    request.write_text(json.dumps(REQUEST))

    result = ask.send(config, request)
    thread.join(5)

    assert result["status"] == "delivered"
    auth, message = (json.loads(line) for line in received)
    assert auth == {"type": "auth", "token": "tok"}
    text = message["message"]["content"]
    assert message["type"] == "user" and message["message"]["role"] == "user"
    assert "LIB/CELL/layout" in text and "UNSAVED" in text and "1 path, 1 rect" in text
    assert "move this leg" in text and str(request) in text


def test_send_without_a_live_session_exits_3_and_keeps_the_request(tmp_path: Path, monkeypatch, capsys) -> None:
    config_path = tmp_path / "config" / "project.toml"
    config_path.parent.mkdir()
    config_path.write_text(_config_text() + f'\n[ask]\nroot = "{tmp_path / "ask"}"\n')
    ask.attach(AskConfig(tmp_path / "ask"), {ask.SOCKET_ENV: str(tmp_path / "gone.sock")})
    request = tmp_path / "r.json"
    request.write_text(json.dumps(REQUEST))

    code = main(["--workspace", str(config_path), "ask", "send", str(request)])

    assert code == 3
    assert json.loads(capsys.readouterr().out)["status"] == "no_session"
    assert request.is_file()


def test_install_passes_inbox_key_and_send_command(tmp_path: Path) -> None:
    config = AskConfig(tmp_path / "ask", "<Key>F9")
    seen: list[str] = []

    def execute_skill(skill: str, timeout: int) -> SimpleNamespace:
        seen.append(skill)
        return SimpleNamespace(output=f'"installed|2|<Key>F9|{tmp_path / "ask" / "inbox"}"', errors=[])

    result = ask.install(SimpleNamespace(execute_skill=execute_skill), config, "codify ask send")
    assert result["menus_added"] == 2
    assert f'askClaudeInstall("{tmp_path / "ask" / "inbox"}" "<Key>F9" "codify ask send")' in seen[0]
    assert ask.SKILL_FILE.is_file() and "askClaudeInstall" in ask.SKILL_FILE.read_text()


def test_highlight_skill_rejects_unknown_kinds() -> None:
    skill = ask.highlight_skill(7, [{"severity": "error", "kind": "box", "coords": [[0, 0], [1, 2]], "label": 'a"b'}])
    assert 'askClaudeShow(7 list(list("error" "box" list(list(0.0000 0.0000) list(1.0000 2.0000)) "a\\"b"))' in skill
    with pytest.raises(ValueError):
        ask.highlight_skill(7, [{"severity": "fatal", "kind": "box", "coords": [[0, 0], [1, 1]]}])


def test_message_names_the_cursor_point_and_the_smallest_shapes_under_it() -> None:
    request = dict(REQUEST, edit_in_place=True, cursor={"top": [12.5, 3.0], "edit": [2.5, 1.0]}, under_cursor=[
        {"path": "XOUT/XS2N", "master": "LIB/VIA/layout", "type": "rect", "layer": "M2", "purpose": "drawing",
         "bbox": [[12.0, 2.0], [13.0, 4.0]], "net": "VDD"},
        {"path": "XOUT", "master": "LIB/OUT/layout", "type": "inst", "bbox": [[0, 0], [50, 50]]},
    ])
    text = ask.message_text(request, Path("/inbox/r.json"))
    assert "Cursor at (12.500, 3.000), in the edit cell (2.500, 1.000)" in text
    assert "XOUT/XS2N (VIA/layout): M2/drawing net VDD 1.000 x 2.000" in text
    assert "XOUT: inst of LIB/OUT/layout" in text
    assert text.index("XS2N") < text.index("inst of")


def test_message_without_a_cursor_point_is_unchanged() -> None:
    assert "Cursor" not in ask.message_text(REQUEST, Path("/inbox/r.json"))
    assert "nothing under it" in ask.message_text(dict(REQUEST, cursor={"top": [1, 2]}), Path("/r.json"))


def test_send_routes_matching_cells_to_their_session_and_the_rest_to_the_default(tmp_path: Path) -> None:
    config = AskConfig(tmp_path / "ask")
    default_sock, routed_sock = tmp_path / "d.sock", tmp_path / "r.sock"
    ask.attach(config, {ask.SOCKET_ENV: str(default_sock), ask.TOKEN_ENV: "d"})
    ask.attach(config, {ask.SOCKET_ENV: str(routed_sock), ask.TOKEN_ENV: "r", ask.SESSION_ENV: "fe"},
               cells=["CELL"])
    request = tmp_path / "r.json"

    thread, received = _receiver(routed_sock)
    request.write_text(json.dumps(REQUEST))
    assert ask.send(config, request)["routed_by"] == ["CELL"]
    thread.join(5)
    assert json.loads(received[0])["token"] == "r"

    thread, received = _receiver(default_sock)
    request.write_text(json.dumps({**REQUEST, "cell": "OTHER"}))
    assert ask.send(config, request)["routed_by"] == "default"
    thread.join(5)
    assert json.loads(received[0])["token"] == "d"
