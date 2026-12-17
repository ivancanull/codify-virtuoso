"""One verified, read-capable Virtuoso Bridge session for this project."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from .config import ProjectConfig


@dataclass(frozen=True)
class VerifiedSession:
    client: Any
    evidence: dict[str, object]


def verify_bridge_connection(
    *,
    env_file: Path,
    expected_profile: str,
    require_live_window: bool = True,
    probe_skill: str = "1+2",
    probe_expected_output: str = "3",
    set_env_file: Callable[[object], object] | None = None,
    load_env: Callable[[], object] | None = None,
    resolve_profile_info: Callable[[], object] | None = None,
    client_factory: Callable[[str], Any] | None = None,
) -> VerifiedSession:
    """Prove one explicit Bridge profile reaches a responsive Virtuoso CIW."""
    if not env_file.is_absolute():
        raise ValueError("Bridge env file must be absolute")
    if not expected_profile.strip():
        raise ValueError("Bridge profile must not be empty")
    if set_env_file is None or load_env is None or resolve_profile_info is None or client_factory is None:
        from virtuoso_bridge import VirtuosoClient
        from virtuoso_bridge.env import load_vb_env, set_runtime_env_file
        from virtuoso_bridge.profile import resolve_profile_info as resolve

        set_env_file = set_env_file or set_runtime_env_file
        load_env = load_env or load_vb_env
        resolve_profile_info = resolve_profile_info or resolve
        client_factory = client_factory or (lambda profile: VirtuosoClient.from_env(profile=profile))

    set_env_file(env_file)
    load_env()
    resolution = resolve_profile_info()
    profile = getattr(resolution, "profile", None)
    source = getattr(resolution, "source", "unknown")
    if profile != expected_profile:
        raise RuntimeError(
            f"Bridge profile mismatch: expected {expected_profile!r}, got {profile!r} from {source}"
        )

    from . import dialogs

    # A stalled request now names the dialog that blocks the CIW (read-only).
    client = dialogs.watch(client_factory(profile))
    probe = client.execute_skill(probe_skill, timeout=5)
    if getattr(probe, "errors", None) or str(getattr(probe, "output", "")).strip().strip('"') != probe_expected_output:
        detail = "; ".join(str(e) for e in getattr(probe, "errors", None) or [])
        raise RuntimeError("Virtuoso Bridge probe did not return the configured expected output"
                           + (f": {detail}" if detail else ""))
    dialogs.remember(client)   # the CIW answers now: learn its PID for later checks
    windows = client.list_windows()
    if require_live_window and not windows:
        raise RuntimeError("Virtuoso Bridge reported no live windows")
    return VerifiedSession(
        client=client,
        evidence={
            "env_file": str(env_file),
            "expected_profile": expected_profile,
            "resolved_profile": profile,
            "profile_source": source,
            "probe_skill": probe_skill,
            "probe_output": probe_expected_output,
            "window_count": len(windows),
        },
    )


def connect_verified(
    config: ProjectConfig,
    *,
    library_name: str | None = None,
    set_env_file: Callable[[object], object] | None = None,
    load_env: Callable[[], object] | None = None,
    resolve_profile_info: Callable[[], object] | None = None,
    client_factory: Callable[[str], Any] | None = None,
) -> VerifiedSession:
    """Load the library-owned Bridge profile and prove CIW and SKILL access."""
    if library_name is not None and library_name != config.library.name:
        raise ValueError(f"design library is not configured: {library_name}")
    session = verify_bridge_connection(
        env_file=config.bridge.env_file,
        expected_profile=config.library.profile,
        require_live_window=config.bridge.require_live_window,
        probe_skill=config.bridge.probe_skill,
        probe_expected_output=config.bridge.probe_expected_output,
        set_env_file=set_env_file,
        load_env=load_env,
        resolve_profile_info=resolve_profile_info,
        client_factory=client_factory,
    )
    evidence = {**session.evidence, "design_library": config.library.name}
    if config.emx is not None and config.emx.load_on_connect:
        evidence["emx"] = _autoload_emx(session.client, config)
    if config.ask is not None and config.ask.load_on_connect:
        evidence["ask"] = _autoload_ask(session.client, config)
    return VerifiedSession(client=session.client, evidence=evidence)


def _autoload_emx(client: Any, config: ProjectConfig) -> dict[str, object]:
    """Opt-in EMX menu load; a failure is recorded, never allowed to block the calling workflow."""
    from .cadence.emx import load_emx_interface

    try:
        return load_emx_interface(client, config.emx)
    except Exception as error:  # noqa: BLE001 - recorded in evidence for the caller to see
        return {"status": "failed", "error": f"{type(error).__name__}: {error}"}


def _autoload_ask(client: Any, config: ProjectConfig) -> dict[str, object]:
    """Opt-in Ask Claude button load; a failure is recorded, never allowed to block the calling workflow."""
    from .cadence.ask import install, send_command

    try:
        return install(client, config.ask, send_command(config.workspace_root))
    except Exception as error:  # noqa: BLE001 - recorded in evidence for the caller to see
        return {"status": "failed", "error": f"{type(error).__name__}: {error}"}
