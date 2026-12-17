"""Offline tests for the independent AC transfer PSF-ASCII contract."""

from __future__ import annotations

import csv
import hashlib
import json
import math
from pathlib import Path

import pytest

import codify_virtuoso.cadence.spectre_ac_transfer_parser as ac_parser
from codify_virtuoso.cadence.spectre_ac_transfer_parser import run_ac_transfer_extraction


CLI = Path(__file__).parents[1] / "scripts" / "spectre" / "parse_ac_transfer_psf.py"


def _dump(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="ascii")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_ac(
    path: Path,
    *,
    frequencies: tuple[str, ...] = ("1e9", "2e9"),
    inputs: tuple[str, ...] = ("(1 1)", "(2 0)"),
    outputs: tuple[str, ...] = ("(-2 2)", "(0 0)"),
) -> None:
    values: list[str] = []
    for frequency, input_value, output_value in zip(frequencies, inputs, outputs):
        values.extend(
            [
                '"freq" {}'.format(frequency),
                '"IN" {}'.format(input_value),
                '"OUT" {}'.format(output_value),
            ]
        )
    path.write_text(
        "HEADER\nPROPERTIES\nSWEEP\n"
        '"freq" 1\n'
        "TRACE\n"
        '"IN" "V"\n'
        '"OUT" "V"\n'
        "VALUE\n"
        + "\n".join(values)
        + "\nEND\n",
        encoding="ascii",
    )


def _base_inputs(tmp_path: Path) -> tuple[Path, Path, Path]:
    source = tmp_path / "source_manifest.json"
    spec = tmp_path / "ac_spec.json"
    raw = tmp_path / "raw" / "psf"
    raw.mkdir(parents=True)
    _dump(source, {"status": "completed", "run_id": "fixture-run"})
    _write_ac(raw / "ac.ac")
    _dump(
        spec,
        {
            "schema_version": "0.1",
            "kind": "spectre_ac_transfer_psf_extraction_spec",
            "result_file": "ac.ac",
            "frequency_key": "freq",
            "input": {"name": "input_voltage", "raw_key": "IN"},
            "output": {"name": "output_voltage", "raw_key": "OUT"},
            "signal_unit": "V",
            "transfer_name": "output_over_input",
        },
    )
    return source, spec, raw


def _run(tmp_path: Path, source: Path, spec: Path, raw: Path, name: str = "out") -> dict:
    return run_ac_transfer_extraction(
        source_manifest=source,
        psf_root=raw,
        spec_path=spec,
        output_dir=tmp_path / name,
        cli_path=CLI,
    )


def test_extracts_complex_transfer_and_retains_zero_output(tmp_path: Path) -> None:
    source, spec, raw = _base_inputs(tmp_path)
    record = _run(tmp_path, source, spec, raw)

    assert record["status"] == "completed"
    with (tmp_path / "out" / "ac_transfer.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    first, second = rows
    assert float(first["transfer_real"]) == pytest.approx(0.0)
    assert float(first["transfer_imag"]) == pytest.approx(2.0)
    assert float(first["transfer_magnitude"]) == pytest.approx(2.0)
    assert float(first["transfer_phase_deg"]) == pytest.approx(90.0)
    assert float(first["transfer_gain_db"]) == pytest.approx(20.0 * math.log10(2.0))
    assert first["status"] == "ok"
    assert float(second["transfer_magnitude"]) == 0.0
    assert second["transfer_phase_deg"] == ""
    assert second["transfer_gain_db"] == ""
    assert second["status"] == "zero_transfer"
    assert record["counts"] == {"rows": 2, "ok": 1, "zero_transfer": 1}
    assert record["column_units"]["transfer_gain_db"] == "dB"


def test_completed_manifest_hashes_every_input_and_processing_file(tmp_path: Path) -> None:
    source, spec, raw = _base_inputs(tmp_path)
    record = _run(tmp_path, source, spec, raw)

    assert record["inputs"]["source_manifest"]["sha256"] == _sha256(source)
    assert record["inputs"]["spec"]["sha256"] == _sha256(spec)
    assert record["inputs"]["raw_files"][0]["sha256"] == _sha256(raw / "ac.ac")
    for identity in [*record["processing_code"].values(), record["output"]]:
        assert identity["sha256"] == _sha256(Path(identity["path"]))


def test_zero_input_fails_without_publishing_csv(tmp_path: Path) -> None:
    source, spec, raw = _base_inputs(tmp_path)
    _write_ac(raw / "ac.ac", inputs=("(1 0)", "(0 0)"), outputs=("(2 0)", "(1 0)"))
    record = _run(tmp_path, source, spec, raw)

    assert record["status"] == "failed"
    assert "input is exactly zero" in record["error"]["message"]
    assert record["inputs"]["raw_files"][0]["sha256"] == _sha256(raw / "ac.ac")
    assert not (tmp_path / "out" / "ac_transfer.csv").exists()
    assert json.loads((tmp_path / "out" / "manifest.json").read_text())["status"] == "failed"


@pytest.mark.parametrize(
    ("frequencies", "message"),
    [
        (("0", "2e9"), "must be positive"),
        (("1e9", "1e9"), "strictly increasing"),
        (("2e9", "1e9"), "strictly increasing"),
    ],
)
def test_rejects_invalid_frequency_grids(
    tmp_path: Path, frequencies: tuple[str, ...], message: str
) -> None:
    source, spec, raw = _base_inputs(tmp_path)
    _write_ac(raw / "ac.ac", frequencies=frequencies)
    record = _run(tmp_path, source, spec, raw)
    assert record["status"] == "failed"
    assert message in record["error"]["message"]
    assert not (tmp_path / "out" / "ac_transfer.csv").exists()


def test_rejects_nonfinite_missing_and_mismatched_vectors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, spec, raw = _base_inputs(tmp_path)
    _write_ac(raw / "ac.ac", outputs=("(1e999 0)", "(1 0)"))
    nonfinite = _run(tmp_path, source, spec, raw, "nonfinite")
    assert nonfinite["status"] == "failed"
    assert "non-finite" in nonfinite["error"]["message"]

    contract = json.loads(spec.read_text())
    contract["output"]["raw_key"] = "MISSING"
    _dump(spec, contract)
    missing = _run(tmp_path, source, spec, raw, "missing")
    assert missing["status"] == "failed"
    assert "required raw key" in missing["error"]["message"]

    _dump(spec, {**contract, "output": {"name": "output_voltage", "raw_key": "OUT"}})
    monkeypatch.setattr(
        ac_parser,
        "read_psf_ascii",
        lambda path: {"freq": [1e9, 2e9], "IN": [1 + 0j], "OUT": [2 + 0j, 3 + 0j]},
    )
    mismatch = _run(tmp_path, source, spec, raw, "mismatch")
    assert mismatch["status"] == "failed"
    assert "vector lengths differ" in mismatch["error"]["message"]


def test_rejects_complex_decoded_frequency(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source, spec, raw = _base_inputs(tmp_path)
    monkeypatch.setattr(
        ac_parser,
        "read_psf_ascii",
        lambda path: {"freq": [1e9 + 1j, 2e9], "IN": [1, 1], "OUT": [2, 2]},
    )
    record = _run(tmp_path, source, spec, raw)
    assert record["status"] == "failed"
    assert "must be real" in record["error"]["message"]


@pytest.mark.parametrize(
    ("input_values", "message"),
    [([], "non-empty vector"), (["not-numeric"], "numeric vector")],
)
def test_rejects_invalid_decoded_ac_vectors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, input_values: list, message: str
) -> None:
    source, spec, raw = _base_inputs(tmp_path)
    monkeypatch.setattr(
        ac_parser,
        "read_psf_ascii",
        lambda path: {"freq": [1e9], "IN": input_values, "OUT": [2 + 0j]},
    )
    record = _run(tmp_path, source, spec, raw)
    assert record["status"] == "failed"
    assert message in record["error"]["message"]


def test_rejects_missing_duplicate_and_escaping_result_files(tmp_path: Path) -> None:
    source, spec, raw = _base_inputs(tmp_path)
    (raw / "ac.ac").unlink()
    missing = _run(tmp_path, source, spec, raw, "missing")
    assert missing["status"] == "failed"
    assert "found 0" in missing["error"]["message"]

    _write_ac(raw / "ac.ac")
    nested = raw / "nested"
    nested.mkdir()
    _write_ac(nested / "ac.ac")
    duplicate = _run(tmp_path, source, spec, raw, "duplicate")
    assert duplicate["status"] == "failed"
    assert "found 2" in duplicate["error"]["message"]

    contract = json.loads(spec.read_text())
    contract["result_file"] = "../ac.ac"
    _dump(spec, contract)
    escape = _run(tmp_path, source, spec, raw, "escape")
    assert escape["status"] == "failed"
    assert "literal relative path" in escape["error"]["message"]

    outside = tmp_path / "outside.ac"
    _write_ac(outside)
    (raw / "external.ac").symlink_to(outside)
    contract["result_file"] = "external.ac"
    _dump(spec, contract)
    symlink_escape = _run(tmp_path, source, spec, raw, "symlink_escape")
    assert symlink_escape["status"] == "failed"
    assert "escapes raw PSF root" in symlink_escape["error"]["message"]


def test_rejects_unknown_spec_fields_and_preserves_existing_output(tmp_path: Path) -> None:
    source, spec, raw = _base_inputs(tmp_path)
    contract = json.loads(spec.read_text())
    contract["unexpected"] = True
    _dump(spec, contract)
    invalid = _run(tmp_path, source, spec, raw, "invalid")
    assert invalid["status"] == "failed"
    assert "requires exactly fields" in invalid["error"]["message"]

    output = tmp_path / "existing"
    output.mkdir()
    marker = output / "keep.txt"
    marker.write_text("unchanged", encoding="ascii")
    with pytest.raises(FileExistsError, match="refusing to overwrite"):
        _run(tmp_path, source, spec, raw, "existing")
    assert marker.read_text() == "unchanged"
    assert not (output / "manifest.json").exists()
