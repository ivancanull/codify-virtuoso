"""Plan and apply a small, explicit subset of Bridge environment actions."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import shutil
import subprocess
from typing import Callable, Literal

BridgeAction = Literal["import", "start", "status"]


@dataclass(frozen=True)
class BridgePlan:
    """A validated Bridge action that has not yet been executed."""

    action: BridgeAction
    argv: tuple[str, ...] = ()
    env_file: Path | None = None
    profile: str | None = None
    source_env: Path | None = None


@dataclass(frozen=True)
class BridgeResult:
    """A secret-free summary of one attempted Bridge environment action."""

    action: BridgeAction
    success: bool
    returncode: int
    env_file: Path | None
    profile: str | None
    error: str | None = None


def plan_bridge_import(*, source_env: Path, destination_env: Path) -> BridgePlan:
    """Plan a copy of an existing env without changing its contents."""
    source = _absolute_path(source_env, "source env")
    destination = _absolute_path(destination_env, "destination env")
    if not source.is_file():
        raise FileNotFoundError(f"source Bridge env does not exist: {source}")
    if destination.exists():
        raise FileExistsError(f"refusing to overwrite Bridge env: {destination}")
    return BridgePlan(action="import", env_file=destination, source_env=source)


def plan_configured_bridge_action(
    *,
    bridge_command: str,
    action: Literal["start", "status"],
    env_file: Path,
    profile: str,
    bind_venv: bool = False,
) -> BridgePlan:
    """Plan a Bridge lifecycle command bound to the project config identity."""
    if not env_file.is_file():
        raise FileNotFoundError(f"Bridge env does not exist: {env_file}")
    if not profile.strip():
        raise ValueError("Bridge profile must not be empty")
    if action == "status" and bind_venv:
        raise ValueError("bind_venv is only valid for start")
    argv = [
        bridge_command,
        action,
        "--env",
        str(env_file),
        "--profile",
        profile,
    ]
    if bind_venv:
        argv.append("--bind-venv")
    return BridgePlan(
        action=action,
        argv=tuple(argv),
        env_file=env_file,
        profile=profile,
    )


def apply_bridge_plan(
    plan: BridgePlan,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> BridgeResult:
    """Apply an explicit plan without displaying Bridge env contents."""
    if plan.action == "import":
        assert plan.source_env is not None
        assert plan.env_file is not None
        try:
            private_root = plan.env_file.parent
            private_root_was_missing = not private_root.exists()
            private_root.mkdir(parents=True, exist_ok=True, mode=0o700)
            if private_root_was_missing:
                private_root.chmod(0o700)
            shutil.copyfile(plan.source_env, plan.env_file)
            plan.env_file.chmod(0o600)
        except OSError:
            return BridgeResult("import", False, 1, plan.env_file, None, "failed to import Bridge env")
        return BridgeResult("import", True, 0, plan.env_file, None)

    try:
        completed = runner(
            list(plan.argv),
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return BridgeResult(
            plan.action,
            False,
            1,
            plan.env_file,
            plan.profile,
            "virtuoso-bridge is unavailable or failed to start",
        )
    if completed.returncode != 0:
        return BridgeResult(
            plan.action,
            False,
            completed.returncode,
            plan.env_file,
            plan.profile,
            f"virtuoso-bridge {plan.action} exited with {completed.returncode}",
        )
    return BridgeResult(plan.action, True, 0, plan.env_file, plan.profile)


def _absolute_path(path: Path, label: str) -> Path:
    if not path.is_absolute():
        raise ValueError(f"{label} must be absolute: {path}")
    return path.resolve()
