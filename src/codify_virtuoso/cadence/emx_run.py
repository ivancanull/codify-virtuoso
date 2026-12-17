"""Run an explicitly exported EMX GDS from a structured experiment input."""

from __future__ import annotations

import hashlib
import json
import os
import shlex
import shutil
import signal
import socket
import subprocess
import threading
import time
from pathlib import Path


_GIB_KIB = 1024 ** 2


def _host_memory() -> tuple[int, int]:
    fields = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        name, value = line.split(":", 1)
        if name in {"MemTotal", "MemAvailable"}:
            fields[name] = int(value.split()[0])
    return fields["MemTotal"], fields["MemAvailable"]


def memory_watchdog() -> dict:
    total, available = _host_memory()
    reserve = max(2 * _GIB_KIB, total // 5)
    budget = max(0, min(total * 65 // 100, available - reserve))
    return {
        "host": socket.getfqdn(), "host_total_kib": total,
        "min_host_available_kib": reserve, "max_group_rss_kib": budget,
        "soft_limit_mib": budget * 85 // (100 * 1024),
        "lowest_host_available_kib": available, "peak_sampled_group_rss_kib": 0,
        "sample_interval_seconds": 1,
    }


def _group_rss(pgid: int) -> int:
    result = subprocess.run(["ps", "-e", "-o", "pgid=", "-o", "rss="], check=True, text=True,
                            stdout=subprocess.PIPE, timeout=2)
    return sum(int(rss) for group, rss in (line.split() for line in result.stdout.splitlines())
               if int(group) == pgid)


def _signal_group(pgid: int, sig: signal.Signals) -> None:
    try:
        os.killpg(pgid, sig)
    except ProcessLookupError:
        pass


def _stop_solver(process: subprocess.Popen) -> None:
    _signal_group(process.pid, signal.SIGTERM)
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        process.poll()
        try:
            os.killpg(process.pid, 0)
        except ProcessLookupError:
            return
        time.sleep(0.1)
    _signal_group(process.pid, signal.SIGKILL)


def _watch_solver(process: subprocess.Popen, watchdog: dict) -> int:
    while process.poll() is None:
        _, available = _host_memory()
        rss = _group_rss(process.pid)
        watchdog["lowest_host_available_kib"] = min(watchdog["lowest_host_available_kib"], available)
        watchdog["peak_sampled_group_rss_kib"] = max(watchdog["peak_sampled_group_rss_kib"], rss)
        if available < watchdog["min_host_available_kib"]:
            watchdog["stop_reason"] = "host_available_memory_below_reserve"
        elif rss > watchdog["max_group_rss_kib"]:
            watchdog["stop_reason"] = "process_group_rss_above_limit"
        if "stop_reason" in watchdog:
            _stop_solver(process)
            break
        try:
            return process.wait(timeout=watchdog["sample_interval_seconds"])
        except subprocess.TimeoutExpired:
            pass
    return process.wait()


class _Interrupted(Exception):
    pass


def _request_stop(signum: int, _frame) -> None:
    raise _Interrupted(signal.Signals(signum).name)


def _write_manifest(path: Path, manifest: dict) -> None:
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(manifest, indent=2) + "\n")
    temporary.replace(path)


def build_command(spec: dict, *, soft_limit_mib: int | None = None) -> list[str]:
    raw = Path(spec["raw_run"])
    sweep = spec["sweep_Hz"]
    if not 0 < sweep["start"] < sweep["stop"] or sweep["step"] <= 0:
        raise ValueError("require 0 < start < stop and step > 0 in Hz")
    ports = spec["ports"]
    if len({p["id"] for p in ports}) != len(ports):
        raise ValueError("port IDs must be unique")
    command = [spec["executable"], str(raw / "geometry.gds"), spec["gds_cell"], spec["process_file"]]
    for port in ports:
        command += ["-p", f'{port["id"]}={port["pin"]}']
        if port["reference"]:
            command += ["-x", port["id"]]
    command += ["--sweep", str(sweep["start"]), str(sweep["stop"]), "--sweep-stepsize", str(sweep["step"])]
    options = spec["solver_options"]
    command += options
    if soft_limit_mib and not any(o == "--max-memory" or o.startswith("--max-memory=") for o in options):
        command += [f"--max-memory={soft_limit_mib}M"]
    command += ["--message-file=" + str(raw / "emxmsg.log"), "--format=touchstone2", "-s", str(raw / "network.s%dp")]
    return command


def check_input(spec: dict, *, soft_limit_mib: int | None = None) -> list[str]:
    """The command, after checking the declared GDS hash and the solver files; nothing is written."""
    command = build_command(spec, soft_limit_mib=soft_limit_mib)
    source = Path(spec["gds_file"])
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    if digest != spec["gds_sha256"]:
        raise ValueError("exported GDS hash differs from the declared input")
    for name in ("executable", "process_file", "cadence_cshrc"):
        if not Path(spec[name]).is_file():
            raise FileNotFoundError(spec[name])
    return command


def run_emx(input_path: Path) -> int:
    manifest = execute_emx(input_path)
    print(json.dumps({"status": manifest["status"], "manifest": str(Path(manifest["input"]["raw_run"]) / "manifest.json")}))
    return 0 if manifest["status"] == "completed" else 1


def execute_emx(input_path: Path) -> dict:
    """Run one EMX extraction into the input's fresh raw_run; returns its manifest."""
    spec = json.loads(input_path.read_text())
    watchdog = memory_watchdog()
    command = check_input(spec, soft_limit_mib=watchdog["soft_limit_mib"])
    source = Path(spec["gds_file"])
    raw = Path(spec["raw_run"])
    raw.mkdir(parents=True, exist_ok=False)
    shutil.copy2(source, raw / "geometry.gds")
    shutil.copy2(input_path, raw / "input.json")
    manifest = {
        "status": "running", "input": spec, "command": command, "memory_watchdog": watchdog,
        "implementation_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "limitations": ["Uses the declared exported GDS; does not read or modify OA", "Solver completion does not establish port correctness or mesh convergence"],
    }
    path = raw / "manifest.json"
    _write_manifest(path, manifest)
    process = None
    previous_handler = None
    try:
        if watchdog["max_group_rss_kib"] < _GIB_KIB:
            watchdog["stop_reason"] = "insufficient_host_memory_at_launch"
            manifest.update(status="failed", returncode=None, outputs=[])
            return manifest
        if threading.current_thread() is threading.main_thread():
            previous_handler = signal.signal(signal.SIGTERM, _request_stop)
        with (raw / "solver.log").open("w") as log:
            process = subprocess.Popen(
                ["/bin/csh", "-c", "source " + shlex.quote(spec["cadence_cshrc"]) + "; exec " + shlex.join(command)],
                cwd=raw, stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
            )
            returncode = _watch_solver(process, watchdog)
        outputs = sorted(p for p in raw.glob("network.s*p") if p.is_file() and p.stat().st_size > 0)
        manifest["returncode"] = returncode
        manifest["status"] = "completed" if returncode == 0 and outputs and "stop_reason" not in watchdog else "failed"
        manifest["outputs"] = [str(p) for p in outputs]
    except (KeyboardInterrupt, _Interrupted) as exc:
        if process is not None:
            _stop_solver(process)
        manifest.update(status="failed", error=f"EMX runner interrupted ({str(exc) or 'SIGINT'})",
                        returncode=process.poll() if process is not None else None, outputs=[])
    except Exception as exc:
        if process is not None:
            _stop_solver(process)
        manifest["status"] = "failed"
        manifest["error"] = str(exc)
        raise
    finally:
        if previous_handler is not None:
            signal.signal(signal.SIGTERM, previous_handler)
        _write_manifest(path, manifest)
    return manifest
