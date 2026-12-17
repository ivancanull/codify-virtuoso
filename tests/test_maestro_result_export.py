from __future__ import annotations

import json
from pathlib import Path

import pytest

from codify_virtuoso.cadence.maestro_result_export import (
    load_recorded_history,
    ocean_expression,
    resolve_test_psf_dirs,
    parse_skill_complex,
    parse_skill_samples,
    result_name,
    validate_sp_grid,
    write_touchstone_s2p,
)


def write_completed_run(path: Path) -> None:
    path.mkdir()
    (path / "manifest.json").write_text(json.dumps({
        "status": "l4_completed",
        "execution": {
            "history": "Interactive.12",
            "results": {"results_dir": "/runs/Interactive.12/psf/hb", "tests": {"dc": "()", "hb": "()"}},
            "test_statuses": {"dc": {"status": "passed"}, "hb": {"status": "passed"}},
        },
    }), encoding="utf-8")


def test_load_recorded_history_reads_the_explicit_history(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    write_completed_run(run_dir)
    _, history, tests = load_recorded_history(run_dir)
    assert history == "Interactive.12"
    assert tests == ["dc", "hb"]


def write_saved_setup_run(path: Path, histories: tuple[str, str]) -> None:
    """The per-test record of run_saved_maestro / apply_design_point."""
    path.mkdir()
    (path / "manifest.json").write_text(json.dumps({
        "status": "l4_completed",
        "execution": {"executions": {
            test: {"history": history, "results": {"history": history, "results_dir": "/sim/{}/psf/{}".format(history, test)}}
            for test, history in zip(("dc", "sp"), histories)
        }},
    }), encoding="utf-8")


def test_load_recorded_history_reads_a_saved_setup_run(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    write_saved_setup_run(run_dir, ("Interactive.0", "Interactive.0"))
    record, history, tests = load_recorded_history(run_dir)
    assert (history, tests) == ("Interactive.0", ["dc", "sp"])
    assert resolve_test_psf_dirs(record, history, tests)["sp"] == Path("/sim/Interactive.0/1/sp/psf")


def test_load_recorded_history_rejects_a_saved_setup_run_with_two_histories(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    write_saved_setup_run(run_dir, ("Interactive.0", "Interactive.1"))
    with pytest.raises(ValueError, match="one explicit Maestro history"):
        load_recorded_history(run_dir)


def test_load_recorded_history_rejects_an_unbound_result_path(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    write_completed_run(run_dir)
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    manifest["execution"]["results"]["results_dir"] = "/runs/Interactive.11/psf/dc"
    (run_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="does not bind"):
        load_recorded_history(run_dir)

    manifest["execution"]["results"]["results_dir"] = "/runs/Interactive.12/psf/dc"
    manifest["execution"]["test_statuses"]["hb"]["status"] = "failed"
    (run_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    _, history, tests = load_recorded_history(run_dir)
    assert history == "Interactive.12"
    assert tests == ["dc", "hb"]


def test_parses_skill_complex_values_and_waveform_chunks() -> None:
    assert parse_skill_complex("complex(-2.73378, 0.048177)") == complex(-2.73378, 0.048177)
    assert parse_skill_complex("2.5") == complex(2.5, 0.0)
    assert parse_skill_samples("((1e+09 complex(-2.0, 0.1)) (2e+09 complex(3.0 -4.0)))") == [
        (1e9, complex(-2.0, 0.1)), (2e9, complex(3.0, -4.0)),
    ]
    with pytest.raises(ValueError, match="non-finite"):
        parse_skill_complex("nan")


def test_ocean_expression_preserves_net_voltage_and_terminal_current() -> None:
    assert ocean_expression({"output_type": "net", "signal_name": "/OUT"}) == 'v("/OUT")'
    assert ocean_expression({"output_type": "terminal", "signal_name": "/VBIAS/PLUS"}) == 'i("/VBIAS/PLUS")'
    assert result_name("dc") == "dcOp"


def test_validates_grid_and_writes_touchstone_in_standard_two_port_order(tmp_path: Path) -> None:
    matrix = {
        "S11": [(1e9, complex(1, 2)), (2e9, complex(3, 4))],
        "S21": [(1e9, complex(5, 6)), (2e9, complex(7, 8))],
        "S12": [(1e9, complex(9, 10)), (2e9, complex(11, 12))],
        "S22": [(1e9, complex(13, 14)), (2e9, complex(15, 16))],
    }
    assert validate_sp_grid(matrix) == [1e9, 2e9]
    path = tmp_path / "result.s2p"
    write_touchstone_s2p(path, matrix, 50.0)
    assert path.read_text(encoding="ascii").splitlines() == [
        "! Two-port S-parameters from explicit Maestro PSF history",
        "# Hz S RI R 50",
        "1000000000 1 2 5 6 9 10 13 14",
        "2000000000 3 4 7 8 11 12 15 16",
    ]
    matrix["S22"] = [(1e9, complex(13, 14)), (3e9, complex(15, 16))]
    with pytest.raises(ValueError, match="differs"):
        validate_sp_grid(matrix)
