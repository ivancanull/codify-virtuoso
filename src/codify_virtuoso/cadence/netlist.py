"""Export one symbolic-variable Spectre circuit netlist through Cadence si."""

from __future__ import annotations

from pathlib import Path, PurePosixPath
import re
import shlex
import tempfile
from typing import Any

from .device_reader import require_identifier


VARIABLE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _require_ok(result: Any, context: str) -> None:
    errors = getattr(result, "errors", None)
    if errors:
        raise RuntimeError(f"{context}: {errors}")


def _design_variable_line(variables: list[str]) -> str:
    if any(not VARIABLE.fullmatch(name) for name in variables):
        raise ValueError("design variables must be identifiers")
    quoted = " ".join(f'"{name}"' for name in variables)
    return f"nlDesignVarNameList '({quoted})"


def _set_design_variables(text: str, variables: list[str]) -> str:
    line = _design_variable_line(variables)
    pattern = re.compile(r"(?m)^\s*nlDesignVarNameList\s+.*$")
    if pattern.search(text):
        return pattern.sub(line, text)
    return text.rstrip() + "\n" + line + "\n"


def export_symbolic_si_netlist(
    client: Any,
    lib: str,
    cell: str,
    variables: list[str],
    raw_run_dir: Path,
) -> dict[str, Any]:
    """Create a fresh raw si run and return downloaded netlist text for checking."""
    from virtuoso_bridge import decode_skill_output
    from virtuoso_bridge.virtuoso.ops import escape_skill_string

    require_identifier(lib, "library")
    require_identifier(cell, "cell")
    remote_run = PurePosixPath(str(raw_run_dir))
    mkdir = client.run_shell_command(f"mkdir {shlex.quote(remote_run.as_posix())}", timeout=30)
    _require_ok(mkdir, "cannot allocate fresh raw netlist run")
    init = client.execute_skill(
        'simInitEnvWithArgs('
        f'"{escape_skill_string(remote_run.as_posix())}" '
        f'"{escape_skill_string(lib)}" "{escape_skill_string(cell)}" '
        '"schematic" "spectre" nil)',
        timeout=60,
    )
    _require_ok(init, "simInitEnvWithArgs failed")
    cds_lib_result = client.execute_skill('simplifyFilename("./cds.lib")', timeout=10)
    _require_ok(cds_lib_result, "cds.lib discovery failed")
    cds_lib = decode_skill_output(str(cds_lib_result.output or "")).strip().strip('"')
    if not cds_lib.startswith("/"):
        raise RuntimeError(f"cds.lib path is not absolute: {cds_lib}")

    remote_si_env = f"{remote_run.as_posix()}/si.env"
    remote_netlist = f"{remote_run.as_posix()}/netlist"
    remote_stdout = f"{remote_run.as_posix()}/si.stdout"
    with tempfile.TemporaryDirectory(prefix="sda-si-") as temporary:
        temporary_path = Path(temporary)
        local_si_env = temporary_path / "si.env"
        downloaded = client.download_file(remote_si_env, local_si_env, timeout=30)
        _require_ok(downloaded, "si.env download failed")
        local_si_env.write_text(
            _set_design_variables(local_si_env.read_text(errors="replace"), variables),
            encoding="utf-8",
        )
        uploaded = client.upload_file(local_si_env, remote_si_env, timeout=30)
        _require_ok(uploaded, "si.env upload failed")
        command = (
            f"cd {shlex.quote(remote_run.as_posix())} ; "
            f"si -batch -cdslib {shlex.quote(cds_lib)} -command nl > {shlex.quote(remote_stdout)}"
        )
        executed = client.run_shell_command(command, timeout=180)
        _require_ok(executed, "si batch netlist failed")
        local_netlist = temporary_path / "netlist"
        netlist_download = client.download_file(remote_netlist, local_netlist, timeout=30)
        _require_ok(netlist_download, "si netlist download failed")
        if not local_netlist.is_file() or local_netlist.stat().st_size == 0:
            raise RuntimeError("si produced no non-empty netlist")
        netlist_text = local_netlist.read_text(errors="replace")
    return {
        "raw_run_dir": remote_run.as_posix(),
        "raw_netlist": remote_netlist,
        "raw_stdout": remote_stdout,
        "variables": variables,
        "netlist_text": netlist_text,
    }
