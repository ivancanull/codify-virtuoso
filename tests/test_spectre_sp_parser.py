"""Offline tests for native two-port SP PSF-ASCII extraction."""

from __future__ import annotations

import csv
import hashlib
import json
import math
from pathlib import Path

import pytest

import codify_virtuoso.cadence.spectre_sp_parser as sp_parser
from codify_virtuoso.cadence.spectre_sp_parser import run_sp_extraction


CLI = Path(__file__).parents[1] / "scripts" / "spectre" / "parse_sp_psf.py"


def _dump(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="ascii")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_sp(
    path: Path,
    *,
    frequencies: tuple[str, ...] = ("1e9", "2e9"),
    s11: tuple[str, ...] = ("(0.1 0.2)", "(0 0)"),
    s21: tuple[str, ...] = ("(2 0)", "(1 -1)"),
    s12: tuple[str, ...] = ("(0.01 0)", "(0.02 0)"),
    s22: tuple[str, ...] = ("(-0.2 0.1)", "(0.3 -0.1)"),
) -> None:
    values: list[str] = []
    for items in zip(frequencies, s11, s21, s12, s22):
        values.extend(
            [
                '"freq" {}'.format(items[0]),
                '"s11" {}'.format(items[1]),
                '"s21" {}'.format(items[2]),
                '"s12" {}'.format(items[3]),
                '"s22" {}'.format(items[4]),
            ]
        )
    path.write_text(
        "HEADER\nPROPERTIES\nSWEEP\n"
        '"freq" 1\n'
        "TRACE\n"
        '"s11" "S"\n"s21" "S"\n"s12" "S"\n"s22" "S"\n'
        "VALUE\n"
        + "\n".join(values)
        + "\nEND\n",
        encoding="ascii",
    )


def _base_inputs(tmp_path: Path) -> tuple[Path, Path, Path]:
    source = tmp_path / "source_manifest.json"
    spec = tmp_path / "sp_spec.json"
    raw = tmp_path / "raw" / "psf"
    raw.mkdir(parents=True)
    _write_sp(raw / "sp.sp")
    _dump(
        source,
        {
            "status": "completed",
            "run_id": "fixture-run",
            "tests": {
                "sp_2port": {
                    "status": "completed",
                    "raw_psf": str(raw),
                    "required_raw_files": ["sp.sp"],
                }
            },
        },
    )
    _dump(
        spec,
        {
            "schema_version": "0.1",
            "kind": "spectre_sp_psf_extraction_spec",
            "test_name": "sp_2port",
            "result_file": "sp.sp",
            "frequency_key": "freq",
            "s_parameters": {
                "S11": {"raw_key": "s11", "unit": "1"},
                "S21": {"raw_key": "s21", "unit": "1"},
                "S12": {"raw_key": "s12", "unit": "1"},
                "S22": {"raw_key": "s22", "unit": "1"},
            },
            "ports": [
                {"name": "PORT0", "reference_impedance_ohm": 50},
                {"name": "PORT1", "reference_impedance_ohm": 40},
            ],
        },
    )
    return source, spec, raw


def _run(tmp_path: Path, source: Path, spec: Path, raw: Path, name: str = "out") -> dict:
    return run_sp_extraction(
        source_manifest=source,
        psf_root=raw,
        spec_path=spec,
        output_dir=tmp_path / name,
        cli_path=CLI,
    )


def test_extracts_native_matrix_and_preserves_exact_zero(tmp_path: Path) -> None:
    source, spec, raw = _base_inputs(tmp_path)
    record = _run(tmp_path, source, spec, raw)

    assert record["status"] == "completed"
    with (tmp_path / "out" / "sparameters.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert float(rows[0]["s11_magnitude"]) == pytest.approx(math.hypot(0.1, 0.2))
    assert float(rows[0]["s21_magnitude_db"]) == pytest.approx(20.0 * math.log10(2.0))
    assert float(rows[1]["s11_magnitude"]) == 0.0
    assert rows[1]["s11_phase_deg"] == ""
    assert rows[1]["s11_magnitude_db"] == ""
    assert record["counts"] == {
        "rows": 2,
        "exact_zeros": {"S11": 1, "S21": 0, "S12": 0, "S22": 0},
    }
    assert record["ports"][1] == {"name": "PORT1", "reference_impedance_ohm": 40.0}


def test_completed_manifest_hashes_inputs_processing_and_output(tmp_path: Path) -> None:
    source, spec, raw = _base_inputs(tmp_path)
    record = _run(tmp_path, source, spec, raw)

    assert record["inputs"]["source_manifest"]["sha256"] == _sha256(source)
    assert record["inputs"]["spec"]["sha256"] == _sha256(spec)
    assert record["inputs"]["raw_files"][0]["sha256"] == _sha256(raw / "sp.sp")
    for identity in [*record["processing_code"].values(), record["output"]]:
        assert identity["sha256"] == _sha256(Path(identity["path"]))


@pytest.mark.parametrize(
    ("frequencies", "message"),
    [
        (("0", "2e9"), "must be positive"),
        (("1e9", "1e9"), "strictly increasing"),
        (("2e9", "1e9"), "strictly increasing"),
    ],
)
def test_rejects_invalid_frequency_grid(
    tmp_path: Path, frequencies: tuple[str, ...], message: str
) -> None:
    source, spec, raw = _base_inputs(tmp_path)
    _write_sp(raw / "sp.sp", frequencies=frequencies)
    record = _run(tmp_path, source, spec, raw)
    assert record["status"] == "failed"
    assert message in record["error"]["message"]
    assert not (tmp_path / "out" / "sparameters.csv").exists()


def test_rejects_missing_nonfinite_and_mismatched_vectors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, spec, raw = _base_inputs(tmp_path)
    contract = json.loads(spec.read_text())
    contract["s_parameters"]["S22"]["raw_key"] = "missing"
    _dump(spec, contract)
    missing = _run(tmp_path, source, spec, raw, "missing")
    assert missing["status"] == "failed"
    assert "required raw key" in missing["error"]["message"]

    _dump(spec, {**contract, "s_parameters": {**contract["s_parameters"], "S22": {"raw_key": "s22", "unit": "1"}}})
    _write_sp(raw / "sp.sp", s21=("(1e999 0)", "(1 0)"))
    nonfinite = _run(tmp_path, source, spec, raw, "nonfinite")
    assert nonfinite["status"] == "failed"
    assert "non-finite" in nonfinite["error"]["message"]

    monkeypatch.setattr(
        sp_parser,
        "read_psf_ascii",
        lambda path: {
            "freq": [1e9, 2e9],
            "s11": [0j, 0j],
            "s21": [1 + 0j],
            "s12": [0j, 0j],
            "s22": [0j, 0j],
        },
    )
    mismatch = _run(tmp_path, source, spec, raw, "mismatch")
    assert mismatch["status"] == "failed"
    assert "vector lengths differ" in mismatch["error"]["message"]


def test_requires_completed_matching_source_manifest(tmp_path: Path) -> None:
    source, spec, raw = _base_inputs(tmp_path)
    source_record = json.loads(source.read_text())
    source_record["tests"]["sp_2port"]["status"] = "failed"
    _dump(source, source_record)
    failed = _run(tmp_path, source, spec, raw, "failed")
    assert failed["status"] == "failed"
    assert "source test status" in failed["error"]["message"]

    source_record["tests"]["sp_2port"]["status"] = "completed"
    source_record["tests"]["sp_2port"]["raw_psf"] = str(tmp_path / "different")
    _dump(source, source_record)
    mismatch = _run(tmp_path, source, spec, raw, "root-mismatch")
    assert mismatch["status"] == "failed"
    assert "does not match" in mismatch["error"]["message"]


def test_rejects_invalid_result_paths_specs_and_existing_output(tmp_path: Path) -> None:
    source, spec, raw = _base_inputs(tmp_path)
    contract = json.loads(spec.read_text())
    contract["result_file"] = "../sp.sp"
    _dump(spec, contract)
    invalid_path = _run(tmp_path, source, spec, raw, "invalid-path")
    assert invalid_path["status"] == "failed"
    assert "literal relative path" in invalid_path["error"]["message"]

    contract["result_file"] = "sp.sp"
    contract["unexpected"] = True
    _dump(spec, contract)
    invalid_spec = _run(tmp_path, source, spec, raw, "invalid-spec")
    assert invalid_spec["status"] == "failed"
    assert "requires exactly fields" in invalid_spec["error"]["message"]

    output = tmp_path / "existing"
    output.mkdir()
    marker = output / "keep.txt"
    marker.write_text("unchanged", encoding="ascii")
    with pytest.raises(FileExistsError, match="refusing to overwrite"):
        _run(tmp_path, source, spec, raw, "existing")
    assert marker.read_text() == "unchanged"
    assert not (output / "manifest.json").exists()
