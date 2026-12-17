"""Check EMX command and watchdog behavior without a licensed solver."""

import hashlib
import json
import sys

import pytest

from codify_virtuoso.cadence import emx_run
from codify_virtuoso.cadence.emx_run import build_command


def fixture():
    return {
        "executable": "/tools/emx", "raw_run": "/runs/example",
        "gds_cell": "coil", "process_file": "/pdk/stack.proc",
        "ports": [{"id": "P0", "pin": "A", "reference": False},
                  {"id": "PG", "pin": "GND", "reference": True}],
        "sweep_Hz": {"start": 1e8, "stop": 2e10, "step": 1e8},
        "solver_options": ["--key=example"],
    }


def test_only_reference_port_is_excluded():
    command = build_command(fixture())
    assert command.count("-x") == 1
    assert command[command.index("-x") + 1] == "PG"
    assert "P0=A" in command
    assert "--key=example" in command


def test_invalid_frequency_interval_is_rejected():
    spec = fixture()
    spec["sweep_Hz"]["stop"] = 1
    with pytest.raises(ValueError):
        build_command(spec)


def test_duplicate_port_ids_are_rejected():
    spec = fixture()
    spec["ports"][1]["id"] = "P0"
    with pytest.raises(ValueError):
        build_command(spec)


def test_multiport_structure_has_no_two_port_assumption():
    spec = fixture()
    spec["gds_cell"] = "transformer"
    spec["ports"] = [
        {"id": f"P{i}", "pin": f"terminal_{i}", "reference": False}
        for i in range(4)
    ] + [{"id": "PG", "pin": "ground", "reference": True}]
    command = build_command(spec)
    assert command.count("-p") == 5
    assert command.count("-x") == 1
    assert command[-1].endswith("network.s%dp")


def test_soft_memory_target_preserves_explicit_solver_option():
    spec = fixture()
    assert "--max-memory=700M" in build_command(spec, soft_limit_mib=700)
    spec["solver_options"].append("--max-memory=500M")
    command = build_command(spec, soft_limit_mib=700)
    assert [arg for arg in command if arg.startswith("--max-memory=")] == ["--max-memory=500M"]


@pytest.mark.parametrize(
    ("condition", "reason"),
    [("rss", "process_group_rss_above_limit"), ("host", "host_available_memory_below_reserve"),
     ("launch", "insufficient_host_memory_at_launch"), ("empty", None), ("complete", None)],
)
def test_run_records_watchdog_and_requires_nonempty_output(tmp_path, monkeypatch, condition, reason):
    spec = fixture()
    solver = tmp_path / "emx"
    body = {
        "empty": "import pathlib; pathlib.Path('network.s1p').touch()",
        "complete": "import pathlib; pathlib.Path('network.s1p').write_text('output')",
    }.get(condition, "import time; time.sleep(30)")
    solver.write_text(f"#!{sys.executable}\n{body}\n")
    solver.chmod(0o700)
    gds = tmp_path / "source.gds"
    gds.write_bytes(b"layout")
    setup = tmp_path / "setup.csh"
    setup.touch()
    spec.update(executable=str(solver), process_file=str(setup), cadence_cshrc=str(setup),
                gds_file=str(gds), gds_sha256=hashlib.sha256(b"layout").hexdigest(),
                raw_run=str(tmp_path / "raw"))
    input_path = tmp_path / "input.json"
    input_path.write_text(json.dumps(spec))
    gib = 1024 ** 2
    first = 20 if condition == "launch" else 80
    later = 10 if condition == "host" else first
    samples = iter([(100 * gib, first * gib)])
    monkeypatch.setattr(emx_run, "_host_memory", lambda: next(samples, (100 * gib, later * gib)))
    if condition == "rss":
        monkeypatch.setattr(emx_run, "_group_rss", lambda _pgid: 61 * gib)

    result = emx_run.execute_emx(input_path)

    assert result["status"] == ("completed" if condition == "complete" else "failed")
    assert result["memory_watchdog"].get("stop_reason") == reason
    assert json.loads((tmp_path / "raw" / "manifest.json").read_text()) == result
    if condition in {"rss", "host"}:
        assert result["returncode"] < 0
    if condition == "launch":
        assert not (tmp_path / "raw" / "solver.log").exists()
