from __future__ import annotations

from pathlib import Path
import stat
import subprocess

import pytest

from codify_virtuoso.workspace.bridge import (
    apply_bridge_plan,
    plan_bridge_import,
    plan_configured_bridge_action,
)


def _bridge_env(tmp_path: Path) -> Path:
    bridge_env = tmp_path / "bridge.env"
    bridge_env.write_text("VB_PROFILE=bridge_profile\n")
    return bridge_env


def test_import_copies_env_without_changing_source_and_restricts_mode(tmp_path: Path) -> None:
    source = tmp_path / "source.env"
    source.write_text("VB_PROFILE=bridge_profile\nVB_REMOTE_HOST=bridge-host\n")
    source.chmod(0o644)
    destination = tmp_path / "private/bridge.env"

    plan = plan_bridge_import(source_env=source, destination_env=destination)
    result = apply_bridge_plan(plan)

    assert result.success is True
    assert source.read_text() == destination.read_text()
    assert stat.S_IMODE(destination.parent.stat().st_mode) == 0o700
    assert stat.S_IMODE(destination.stat().st_mode) == 0o600
    assert stat.S_IMODE(source.stat().st_mode) == 0o644


def test_import_refuses_existing_destination(tmp_path: Path) -> None:
    source = tmp_path / "source.env"
    destination = tmp_path / "destination.env"
    source.write_text("VB_PROFILE=bridge_profile\n")
    destination.write_text("existing\n")

    with pytest.raises(FileExistsError, match="refusing to overwrite"):
        plan_bridge_import(source_env=source, destination_env=destination)


def test_configured_start_uses_the_explicit_env_and_profile(tmp_path: Path) -> None:
    plan = plan_configured_bridge_action(
        bridge_command="virtuoso-bridge",
        action="start",
        env_file=_bridge_env(tmp_path),
        profile="bridge_profile",
        bind_venv=True,
    )

    assert plan.argv == (
        "virtuoso-bridge",
        "start",
        "--env",
        str(tmp_path / "bridge.env"),
        "--profile",
        "bridge_profile",
        "--bind-venv",
    )


def test_status_rejects_venv_binding_and_failed_bridge_output_is_not_exposed(tmp_path: Path) -> None:
    bridge_env = _bridge_env(tmp_path)
    with pytest.raises(ValueError, match="only valid for start"):
        plan_configured_bridge_action(
            bridge_command="virtuoso-bridge",
            action="status",
            env_file=bridge_env,
            profile="bridge_profile",
            bind_venv=True,
        )

    plan = plan_configured_bridge_action(
        bridge_command="virtuoso-bridge",
        action="status",
        env_file=bridge_env,
        profile="bridge_profile",
    )

    def failed_runner(*_args: object, **_kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess([], 7, stdout="secret=do-not-print", stderr="secret")

    result = apply_bridge_plan(plan, runner=failed_runner)
    assert result.success is False
    assert result.error == "virtuoso-bridge status exited with 7"


def test_missing_bridge_command_is_a_stable_prerequisite_failure(tmp_path: Path) -> None:
    plan = plan_configured_bridge_action(
        bridge_command="virtuoso-bridge",
        action="status",
        env_file=_bridge_env(tmp_path),
        profile="bridge_profile",
    )

    def missing_runner(*_args: object, **_kwargs: object) -> subprocess.CompletedProcess[str]:
        raise FileNotFoundError

    result = apply_bridge_plan(plan, runner=missing_runner)
    assert result.success is False
    assert result.error == "virtuoso-bridge is unavailable or failed to start"
