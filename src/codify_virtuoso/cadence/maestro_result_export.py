"""Export explicit completed Maestro DC and two-port SP results.

The Bridge CIW and the local exporter do not necessarily share a filesystem.
Consequently, this module reads PSF values through the Bridge response and
writes portable artifacts locally rather than relying on ``ocnPrint`` files.
"""

from __future__ import annotations

import csv
import json
import math
import re
from pathlib import Path
from typing import Any


NUMBER = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
COMPLEX = re.compile(r"complex\(\s*(%s)\s*,?\s*(%s)\s*\)" % (NUMBER, NUMBER))
SAMPLE = re.compile(r"\(\s*(%s)\s+(complex\([^)]*\))\s*\)" % NUMBER)


def _recorded_execution(execution: Any) -> tuple[str, str, list[str]]:
    """History, results directory and tests of either recorded execution shape.

    A coordinate run records one top-level history and results block. A saved-setup run
    (run_saved_maestro, apply_design_point) records each test under ``executions``; there
    every test must bind the same history and every results path must contain it.
    """
    if not isinstance(execution, dict):
        raise ValueError("completed run has no execution record")
    executions = execution.get("executions")
    if isinstance(executions, dict) and executions:
        histories = {str(item.get("history")) for item in executions.values() if isinstance(item, dict)}
        if len(histories) != 1 or len(executions) != sum(isinstance(item, dict) for item in executions.values()):
            raise ValueError("saved-setup run does not bind one explicit Maestro history: {}".format(sorted(histories)))
        history = histories.pop()
        results_dirs = [item.get("results", {}).get("results_dir") for item in executions.values()]
        if not history or not all(isinstance(path, str) and "/{}/".format(history) in path for path in results_dirs):
            raise ValueError("recorded results directories do not bind history {}".format(history))
        return history, str(results_dirs[0]), list(executions)
    history = execution.get("history")
    results = execution.get("results")
    if not isinstance(history, str) or not history:
        raise ValueError("completed run has no explicit Maestro history")
    if not isinstance(results, dict) or not isinstance(results.get("results_dir"), str):
        raise ValueError("completed run has no explicit Maestro results directory")
    if "/{}/".format(history) not in results["results_dir"]:
        raise ValueError("recorded results directory does not bind history {}".format(history))
    tests = results.get("tests")
    if not isinstance(tests, dict) or not tests:
        raise ValueError("completed run lacks explicit test result records")
    return history, results["results_dir"], list(tests)


def load_recorded_history(run_dir: Path) -> tuple[dict[str, Any], str, list[str]]:
    """Read the explicitly recorded Maestro history without choosing one."""
    manifest_path = run_dir / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError("run manifest is absent: {}".format(manifest_path))
    record = json.loads(manifest_path.read_text(encoding="utf-8"))
    history, _, tests = _recorded_execution(record.get("execution"))
    return record, history, tests


def load_raw_output_plan(path: Path) -> dict[str, dict[str, Any]]:
    """Read the signals and analyses declared by a Maestro manifest."""
    manifest = json.loads(path.read_text(encoding="utf-8"))
    tests = manifest.get("tests")
    if not isinstance(tests, list):
        raise ValueError("source manifest requires a tests list")
    plan: dict[str, dict[str, Any]] = {}
    for test in tests:
        if not isinstance(test, dict) or not isinstance(test.get("name"), str):
            raise ValueError("source manifest contains an invalid test")
        analysis, outputs = test.get("analysis"), test.get("outputs")
        if not isinstance(analysis, dict) or not isinstance(analysis.get("name"), str) or not isinstance(outputs, list):
            raise ValueError("manifest test {} lacks analysis or outputs".format(test["name"]))
        plan[test["name"]] = {"analysis": analysis["name"], "outputs": outputs}
    return plan


def resolve_test_psf_dirs(record: dict[str, Any], history: str, tests: list[str]) -> dict[str, Path]:
    """Resolve point-1 PSF paths under the explicit recorded history."""
    results_dir = Path(_recorded_execution(record["execution"])[1])
    try:
        index = results_dir.parts.index(history)
    except ValueError as error:
        raise ValueError("recorded result path cannot locate history {}".format(history)) from error
    root = Path(*results_dir.parts[: index + 1])
    return {test: root / "1" / test / "psf" for test in tests}


def _require(result: Any, context: str) -> str:
    errors = getattr(result, "errors", None)
    if errors:
        raise RuntimeError("{}: {}".format(context, errors))
    output = str(getattr(result, "output", "") or "").strip()
    if "*Error*" in output:
        raise RuntimeError("{}: {}".format(context, output))
    return output


def _escape_skill(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def result_name(analysis: str) -> str:
    return "dcOp" if analysis == "dc" else analysis


def ocean_expression(output: dict[str, str]) -> str:
    return '{}("{}")'.format("v" if output["output_type"] == "net" else "i", _escape_skill(output["signal_name"]))


def parse_skill_complex(raw: str) -> complex:
    """Parse a finite SKILL real or ``complex(real, imag)`` return value."""
    text = raw.strip().strip('"')
    match = COMPLEX.fullmatch(text)
    value = complex(float(match.group(1)), float(match.group(2))) if match else complex(float(text), 0.0)
    if not (math.isfinite(value.real) and math.isfinite(value.imag)):
        raise ValueError("SKILL returned a non-finite value: {}".format(raw))
    return value


def parse_skill_samples(raw: str) -> list[tuple[float, complex]]:
    """Parse a Bridge-returned SKILL list of ``(frequency complex-value)`` rows."""
    samples: list[tuple[float, complex]] = []
    for match in SAMPLE.finditer(raw):
        frequency = float(match.group(1))
        value = parse_skill_complex(match.group(2))
        if not math.isfinite(frequency):
            raise ValueError("SKILL returned a non-finite frequency")
        samples.append((frequency, value))
    if not samples:
        raise ValueError("SKILL returned no waveform samples: {}".format(raw[:120]))
    return samples


def _sp_chunk_command(psf_dir: Path, row: int, column: int, start: int, stop: int) -> str:
    """Read a bounded Sij vector slice entirely from one explicit PSF path."""
    return (
        'let((rbResult rbWave rbX rbY rbRows rbIndex) '
        'rbResult=openResults("{}") selectResults("sp") '
        'rbWave=sp({} {} ?result "sp") rbX=drGetWaveformXVec(rbWave) rbY=drGetWaveformYVec(rbWave) '
        'rbRows=nil for(rbIndex {} {} rbRows=cons(list(drGetElem(rbX rbIndex) drGetElem(rbY rbIndex)) rbRows)) '
        'closeResults(rbResult) reverse(rbRows))'
    ).format(_escape_skill(str(psf_dir)), row, column, start, stop - 1)


def _sp_length_command(psf_dir: Path, row: int, column: int) -> str:
    return (
        'let((rbResult rbWave rbY rbLength) rbResult=openResults("{}") selectResults("sp") '
        'rbWave=sp({} {} ?result "sp") rbY=drGetWaveformYVec(rbWave) rbLength=drVectorLength(rbY) '
        'closeResults(rbResult) rbLength)'
    ).format(_escape_skill(str(psf_dir)), row, column)


def extract_sp_matrix(client: Any, *, psf_dir: Path, row: int, column: int, chunk_size: int = 64) -> list[tuple[float, complex]]:
    """Read one complete Sij waveform in chunks, without a shared temp file."""
    if chunk_size < 1:
        raise ValueError("chunk_size must be positive")
    raw_length = _require(client.execute_skill(_sp_length_command(psf_dir, row, column), timeout=60), "read S{}{} vector length".format(row, column))
    try:
        length = int(raw_length.strip().strip('"'))
    except ValueError as error:
        raise ValueError("S{}{} vector length is invalid: {}".format(row, column, raw_length)) from error
    if length < 1:
        raise ValueError("S{}{} vector has no samples".format(row, column))
    samples: list[tuple[float, complex]] = []
    for start in range(0, length, chunk_size):
        stop = min(start + chunk_size, length)
        chunk = parse_skill_samples(_require(client.execute_skill(_sp_chunk_command(psf_dir, row, column, start, stop), timeout=60), "read S{}{} chunk at {}".format(row, column, start)))
        if len(chunk) != stop - start:
            raise ValueError("S{}{} chunk at {} returned {} samples, expected {}".format(row, column, start, len(chunk), stop - start))
        samples.extend(chunk)
    frequencies = [frequency for frequency, _ in samples]
    if any(right <= left for left, right in zip(frequencies, frequencies[1:])):
        raise ValueError("S{}{} frequency grid is not strictly increasing".format(row, column))
    return samples


def validate_sp_grid(matrix: dict[str, list[tuple[float, complex]]]) -> list[float]:
    """Require all four S-parameters to share the exact sampled grid."""
    required = ("S11", "S21", "S12", "S22")
    if tuple(matrix) != required:
        raise ValueError("SP matrix must contain S11, S21, S12, and S22 in order")
    grid = [item[0] for item in matrix["S11"]]
    if not grid:
        raise ValueError("S11 has no samples")
    for name in required[1:]:
        candidate = [item[0] for item in matrix[name]]
        if candidate != grid:
            raise ValueError("{} frequency grid differs from S11".format(name))
    return grid


def write_touchstone_s2p(path: Path, matrix: dict[str, list[tuple[float, complex]]], reference_impedance_ohm: float) -> None:
    """Write a standard two-port Touchstone v1 RI file in port order P1, P2."""
    if not math.isfinite(reference_impedance_ohm) or reference_impedance_ohm <= 0:
        raise ValueError("reference impedance must be a positive finite value")
    grid = validate_sp_grid(matrix)
    with path.open("x", encoding="ascii", newline="\n") as stream:
        stream.write("! Two-port S-parameters from explicit Maestro PSF history\n")
        stream.write("# Hz S RI R {:.17g}\n".format(reference_impedance_ohm))
        for index, frequency in enumerate(grid):
            values = [matrix[name][index][1] for name in ("S11", "S21", "S12", "S22")]
            stream.write("{:.17g} {}\n".format(frequency, " ".join("{:.17g} {:.17g}".format(value.real, value.imag) for value in values)))


def _read_dc_value(client: Any, *, psf_dir: Path, analysis: str, output: dict[str, str]) -> complex:
    expression = ocean_expression(output)
    command = 'let((rbResult rbValue) rbResult=openResults("{}") selectResults("{}") rbValue={} closeResults(rbResult) rbValue)'.format(
        _escape_skill(str(psf_dir)), _escape_skill(result_name(analysis)), expression)
    return parse_skill_complex(_require(client.execute_skill(command, timeout=60), "read {}".format(output["name"])))


def export_dc_scalars_csv(client: Any, *, run_id: str, history: str, test: str, plan: dict[str, Any], psf_dir: Path, path: Path) -> dict[str, object]:
    """Export manifest-declared DC nets and terminal currents to one readable CSV."""
    rows: list[dict[str, str]] = []
    for output in plan["outputs"]:
        if output.get("output_type") not in {"net", "terminal"}:
            continue
        if not isinstance(output.get("name"), str) or not isinstance(output.get("signal_name"), str):
            raise ValueError("DC output is missing name or signal_name")
        value = _read_dc_value(client, psf_dir=psf_dir, analysis=str(plan["analysis"]), output=output)
        rows.append({"run_id": run_id, "maestro_history": history, "test": test, "signal_name": output["signal_name"], "output_type": output["output_type"], "quantity": "voltage" if output["output_type"] == "net" else "current", "unit": "V" if output["output_type"] == "net" else "A", "value_re": "{:.17g}".format(value.real), "value_im": "{:.17g}".format(value.imag)})
    if not rows:
        raise ValueError("DC test declares no raw nets or terminal currents")
    with path.open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return {"test": test, "analysis": plan["analysis"], "psf_dir": str(psf_dir), "samples": len(rows), "csv": str(path)}


def export_two_port_results(client: Any, *, run_id: str, history: str, plan: dict[str, dict[str, Any]], psf_dirs: dict[str, Path], output_dir: Path, export_id: str, reference_impedance_ohm: float) -> dict[str, object]:
    """Export one declared DC test and one declared two-port SP test."""
    dc_tests = [(name, item) for name, item in plan.items() if item["analysis"] == "dc"]
    sp_tests = [(name, item) for name, item in plan.items() if item["analysis"] == "sp"]
    if len(dc_tests) != 1 or len(sp_tests) != 1:
        raise ValueError("export requires exactly one DC test and one SP test")
    dc_name, dc_plan = dc_tests[0]
    sp_name, _ = sp_tests[0]
    dc_path = output_dir / "dc_op.csv"
    s2p_path = output_dir / "cascode_general_sparam_{}.s2p".format(export_id)
    dc = export_dc_scalars_csv(client, run_id=run_id, history=history, test=dc_name, plan=dc_plan, psf_dir=psf_dirs[dc_name], path=dc_path)
    matrix = {name: extract_sp_matrix(client, psf_dir=psf_dirs[sp_name], row=row, column=column) for name, row, column in (("S11", 1, 1), ("S21", 2, 1), ("S12", 1, 2), ("S22", 2, 2))}
    write_touchstone_s2p(s2p_path, matrix, reference_impedance_ohm)
    return {"dc": dc, "sp": {"test": sp_name, "analysis": "sp", "psf_dir": str(psf_dirs[sp_name]), "port_order": ["P1", "P2"], "reference_impedance_ohm": reference_impedance_ohm, "samples": len(matrix["S11"]), "touchstone": str(s2p_path)}}
