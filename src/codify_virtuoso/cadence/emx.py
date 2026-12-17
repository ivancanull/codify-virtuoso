"""Load the Cadence EMX Virtuoso interface (the layout-window EMX menu) into one live session."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..config import EmxConfig


# Fixed location of the interface inside an EMX install; emxconfig.il loads emxform.ils itself.
INTERFACE_CONFIG = Path("share/emx/virtuoso_ui/emxinterface/emxskill/emxconfig.il")
EMX_EXECUTABLE = Path("bin/emx")


def _skill_string(value: str) -> str:
    if '"' in value or "\\" in value or "\n" in value:
        raise ValueError(f"path is not a plain SKILL string: {value!r}")
    return f'"{value}"'


def required_files(emx: EmxConfig) -> dict[str, Path]:
    """The three files that must exist before Virtuoso is asked to load anything."""
    return {
        "emx_executable": emx.home / EMX_EXECUTABLE,
        "interface_config": emx.home / INTERFACE_CONFIG,
        "process_file": emx.process_path / emx.process_name,
    }


def load_emx_interface_skill(emx: EmxConfig) -> str:
    """Load the interface once per session, then point it at the configured process file.

    emxconfig.il derives EMX_path and EMX_interface_path from EMXHOME, so EMXHOME is set
    first. The form reads EMX_process_path through importSkillVar, a live binding, so
    setting the process after the load takes effect for every EMX form opened later.
    """
    files = required_files(emx)
    return f'''let((already)
  already = boundp('EMX_interface_path) && boundp('EMX_path)
  unless(already
    setShellEnvVar(strcat("EMXHOME=" {_skill_string(str(emx.home))}))
    load({_skill_string(str(files["interface_config"]))}))
  EMX_process_path = {_skill_string(str(emx.process_path))}
  EMX_process_name = {_skill_string(emx.process_name)}
  EMX_user_parameters = {_skill_string(emx.user_parameters)}
  sprintf(nil "%s|%s|%s|%s|%s" if(already "already_loaded" "loaded")
    EMX_interface_path EMX_path EMX_process_path EMX_process_name))'''


def load_emx_interface(client: Any, emx: EmxConfig) -> dict[str, object]:
    """Load the EMX menu into the live session and return the values Virtuoso now holds."""
    files = required_files(emx)
    missing = [f"{name}: {path}" for name, path in files.items() if not path.is_file()]
    if missing:
        raise FileNotFoundError("EMX setup files are missing: " + "; ".join(missing))

    result = client.execute_skill(load_emx_interface_skill(emx), timeout=120)
    if getattr(result, "errors", None):
        raise RuntimeError(f"EMX interface load failed: {result.errors}")

    fields = str(getattr(result, "output", "")).strip().strip('"').split("|")
    if len(fields) != 5:
        raise RuntimeError(f"unexpected EMX interface load output: {getattr(result, 'output', '')!r}")
    status, interface_path, emx_path, process_path, process_name = fields
    if (process_path, process_name) != (str(emx.process_path), emx.process_name):
        raise RuntimeError(f"EMX process readback mismatch: {process_path}/{process_name}")
    return {
        "status": status,
        "interface_path": interface_path,
        "emx_path": emx_path,
        "process_path": process_path,
        "process_name": process_name,
        "user_parameters": emx.user_parameters,
        "files": {name: str(path) for name, path in files.items()},
    }
