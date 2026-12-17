from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from codify_virtuoso.cadence.emx import load_emx_interface, load_emx_interface_skill, required_files
from codify_virtuoso.config import EmxConfig, load_project_config
from codify_virtuoso.session import connect_verified

from test_config_session import _config_text


def _emx_install(tmp_path: Path) -> EmxConfig:
    emx = EmxConfig(
        home=tmp_path / "EMX",
        process_path=tmp_path / "procs",
        process_name="stack_nominal.proc",
        load_on_connect=False,
    )
    for path in required_files(emx).values():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("")
    return emx


def _client(output: str, seen: list[str] | None = None) -> SimpleNamespace:
    def execute_skill(skill: str, timeout: int) -> SimpleNamespace:
        if seen is not None:
            seen.append(skill)
        return SimpleNamespace(output=output if "EMX" in skill else "3", errors=[])

    return SimpleNamespace(execute_skill=execute_skill, list_windows=lambda: [{"num": "1"}])


def test_emx_section_is_optional_and_parsed(tmp_path: Path) -> None:
    config_path = tmp_path / "project.toml"
    config_path.write_text(_config_text())
    assert load_project_config(config_path).emx is None

    config_path.write_text(_config_text() + (
        '\n[emx]\nhome = "/emx"\nprocess_path = "/procs"\n'
        'process_name = "stack_nominal.proc"\nload_on_connect = true\n'
    ))
    emx = load_project_config(config_path).emx
    assert emx == EmxConfig(Path("/emx"), Path("/procs"), "stack_nominal.proc", True)


def test_emx_section_rejects_a_process_path_in_the_name(tmp_path: Path) -> None:
    config_path = tmp_path / "project.toml"
    config_path.write_text(_config_text() + (
        '\n[emx]\nhome = "/emx"\nprocess_path = "/procs"\nprocess_name = "sub/stack.proc"\n'
    ))
    with pytest.raises(ValueError, match="process_name"):
        load_project_config(config_path)


def test_skill_sets_emxhome_before_load_and_the_process_after(tmp_path: Path) -> None:
    emx = _emx_install(tmp_path)
    skill = load_emx_interface_skill(emx)
    assert skill.index("setShellEnvVar") < skill.index("load(") < skill.index("EMX_process_path =")
    assert str(emx.home / "share/emx/virtuoso_ui/emxinterface/emxskill/emxconfig.il") in skill


def test_load_refuses_missing_files_before_touching_virtuoso(tmp_path: Path) -> None:
    emx = EmxConfig(tmp_path, tmp_path, "absent.proc", False)
    seen: list[str] = []
    with pytest.raises(FileNotFoundError, match="process_file"):
        load_emx_interface(_client("", seen), emx)
    assert seen == []


def test_load_reads_back_the_process_virtuoso_now_holds(tmp_path: Path) -> None:
    emx = _emx_install(tmp_path)
    output = f'"loaded|/iface|/emx/bin|{emx.process_path}|{emx.process_name}"'
    record = load_emx_interface(_client(output), emx)
    assert record["status"] == "loaded"

    with pytest.raises(RuntimeError, match="mismatch"):
        load_emx_interface(_client(f'"loaded|/iface|/emx/bin|/other|{emx.process_name}"'), emx)


def test_connect_autoloads_only_when_asked_and_records_failure(tmp_path: Path) -> None:
    config_path = tmp_path / "project.toml"
    config_path.write_text(_config_text() + (
        f'\n[emx]\nhome = "{tmp_path}/none"\nprocess_path = "{tmp_path}"\n'
        'process_name = "absent.proc"\nload_on_connect = true\n'
    ))
    config = load_project_config(config_path)
    session = connect_verified(
        config,
        set_env_file=lambda path: None,
        load_env=lambda: None,
        resolve_profile_info=lambda: SimpleNamespace(profile="example", source="runtime_env"),
        client_factory=lambda profile: _client(""),
    )
    assert session.evidence["emx"]["status"] == "failed"
    assert "FileNotFoundError" in session.evidence["emx"]["error"]
