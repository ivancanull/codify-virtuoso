"""Report whether one machine can run Codify workflows against one project.

This is a read-only environment gate for a newly cloned workspace. It never
contacts Bridge, starts a process, creates a directory, or prints the contents
of a credential-bearing environment file.
"""

from __future__ import annotations

import importlib
import importlib.metadata
import shutil
import sys
from pathlib import Path

from ..config import ProjectConfig, load_project_config
from ..paths import repo_root


REQUIRED_PYTHON = (3, 12)

# The scripts a design project still wires into its own wrappers (the Maestro and deck
# commands moved to the `codify` CLI). A checkout without these cannot run the flow.
REQUIRED_SCRIPTS = (
    "maestro/export_batch_spectre_scs.py",
)

OK = "ok"
WARNING = "warning"
FAILED = "failed"


def check_environment(*, config_path: Path | None = None) -> dict[str, object]:
    """Collect every environment fact needed before the first Cadence call."""
    checks: list[dict[str, str]] = [
        _check_python(),
        _check_codify_package(),
        _check_codify_scripts(),
        _check_bridge_package(),
        _check_bridge_cli(),
    ]

    if config_path is not None:
        checks.extend(_check_project(config_path))

    blocked = any(check["status"] == FAILED for check in checks)
    return {"status": "blocked" if blocked else "ready", "checks": checks}


def render_report(report: dict[str, object]) -> str:
    """Render the report as aligned text for direct terminal review."""
    checks = report["checks"]
    width = max((len(str(check["name"])) for check in checks), default=0)
    lines = [f"[{check['status']:>7}] {str(check['name']):<{width}}  {check['detail']}" for check in checks]
    lines.append(f"environment: {report['status']}")
    return "\n".join(lines)


def _check_python() -> dict[str, str]:
    observed = sys.version_info[:3]
    required = ".".join(str(part) for part in REQUIRED_PYTHON)
    detail = ".".join(str(part) for part in observed) + f" at {sys.executable}"
    if observed[: len(REQUIRED_PYTHON)] < REQUIRED_PYTHON:
        return _check("python", FAILED, f"{detail} (requires {required} or newer)")
    return _check("python", OK, detail)


def _check_codify_package() -> dict[str, str]:
    module = importlib.import_module("codify_virtuoso")
    location = Path(module.__file__).parent
    return _check("codify_virtuoso", OK, f"{_distribution_version('codify-virtuoso', module)} at {location}")


def _check_codify_scripts() -> dict[str, str]:
    try:
        root = repo_root()
    except FileNotFoundError as error:
        return _check("codify_scripts", FAILED, str(error))

    missing = [name for name in REQUIRED_SCRIPTS if not (root / "scripts" / name).is_file()]
    if missing:
        return _check("codify_scripts", FAILED, f"{root} is missing: {', '.join(missing)}")
    return _check("codify_scripts", OK, f"{len(REQUIRED_SCRIPTS)} required commands under {root / 'scripts'}")


def _check_bridge_package() -> dict[str, str]:
    try:
        module = importlib.import_module("virtuoso_bridge")
    except ImportError as error:
        return _check("virtuoso_bridge", FAILED, f"not importable: {error}")
    location = Path(module.__file__).parent
    return _check("virtuoso_bridge", OK, f"{_distribution_version('virtuoso-bridge', module)} at {location}")


def _check_bridge_cli() -> dict[str, str]:
    """Require the CLI to come from the same environment as this interpreter.

    A PATH entry from a different virtual environment runs a different Bridge
    build than the imported package, which is silent until a live session.
    """
    executable = shutil.which("virtuoso-bridge")
    if executable is None:
        return _check("virtuoso_bridge_cli", WARNING, "virtuoso-bridge is not on PATH")

    # Do not resolve either path: a virtual environment interpreter is a
    # symlink into its base Python, and resolving it discards the venv.
    interpreter_dir = Path(sys.executable).parent
    if Path(executable).parent != interpreter_dir:
        return _check(
            "virtuoso_bridge_cli",
            WARNING,
            f"{executable} is outside the running environment {interpreter_dir}",
        )
    return _check("virtuoso_bridge_cli", OK, executable)


def _check_project(config_path: Path) -> list[dict[str, str]]:
    resolved = config_path.resolve()
    try:
        config = load_project_config(resolved)
    except (OSError, KeyError, TypeError, ValueError) as error:
        return [_check("project_config", FAILED, f"{resolved}: {error}")]

    checks = [_check("project_config", OK, f"{resolved} (library {config.library.name}, profile {config.library.profile})")]
    checks.append(_check_bridge_env(config))

    for name, path in (
        ("oa_root", config.library.oa_root),
        ("spectre_model_root", config.spectre.model_root),
        ("spectre_runtime_csh", config.spectre.pdk_runtime_csh),
    ):
        checks.append(_check_existing(name, path, required=True))

    for name, path in (
        ("design_root", config.design_root),
        ("evidence_root", config.evidence_root),
        ("run_root", config.run_root),
        ("raw_run_root", config.raw_run_root),
    ):
        checks.append(_check_existing(name, path, required=False))

    return checks


def _check_bridge_env(config: ProjectConfig) -> dict[str, str]:
    """Confirm the referenced Bridge env exists and is private, never read it."""
    env_file = config.bridge.env_file
    if not env_file.is_file():
        return _check("bridge_env_file", FAILED, f"{env_file} does not exist")
    mode = env_file.stat().st_mode & 0o777
    if mode & 0o077:
        return _check("bridge_env_file", WARNING, f"{env_file} is mode {mode:03o}; expected 600")
    return _check("bridge_env_file", OK, f"{env_file} (mode {mode:03o})")


def _check_existing(name: str, path: Path, *, required: bool) -> dict[str, str]:
    if path.exists():
        return _check(name, OK, str(path))
    status = FAILED if required else WARNING
    suffix = "does not exist" if required else "does not exist yet"
    return _check(name, status, f"{path} {suffix}")


def _distribution_version(distribution: str, module: object) -> str:
    """Prefer installed distribution metadata; fall back to a path-injected import."""
    try:
        return importlib.metadata.version(distribution)
    except importlib.metadata.PackageNotFoundError:
        return str(getattr(module, "__version__", "not installed"))


def _check(name: str, status: str, detail: str) -> dict[str, str]:
    return {"name": name, "status": status, "detail": detail}
