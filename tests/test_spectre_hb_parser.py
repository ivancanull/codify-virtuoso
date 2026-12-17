"""Offline tests for metric-neutral harmonic-balance PSF-ASCII extraction."""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

import pytest

import codify_virtuoso.cadence.spectre_hb_parser as hb_parser
from codify_virtuoso.cadence.spectre_hb_parser import run_hb_extraction


CLI = Path(__file__).parents[1] / "scripts" / "spectre" / "parse_hb_psf.py"


def _dump(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="ascii")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_parent(path: Path, values: tuple[str, ...] = ("1e-3", "2e-3")) -> None:
    path.write_text(
        "HEADER\nPROPERTIES\nSWEEP\n\"Vin\" 1\nVALUE\n"
        + "\n".join('"Vin" {}'.format(value) for value in values)
        + "\nEND\n",
        encoding="ascii",
    )


def _write_point(
    path: Path,
    *,
    frequencies: tuple[str, ...] = ("0", "140e9", "280e9"),
    output: tuple[str, ...] = ("(1 0)", "(0 1)", "(0 0)"),
    current: tuple[str, ...] = ("(0.1 0)", "(0.2 0)", "(0.3 0)"),
) -> None:
    values: list[str] = []
    for items in zip(frequencies, output, current):
        values.extend(
            ['"freq" {}'.format(items[0]), '"VOUT" {}'.format(items[1]), '"RLOAD:p" {}'.format(items[2])]
        )
    path.write_text(
        "HEADER\nPROPERTIES\nSWEEP\n\"freq\" 1\nTRACE\n\"VOUT\" \"V\"\n\"RLOAD:p\" \"I\"\nVALUE\n"
        + "\n".join(values)
        + "\nEND\n",
        encoding="ascii",
    )


def _base_inputs(tmp_path: Path) -> tuple[Path, Path, Path]:
    raw = tmp_path / "raw" / "psf"
    raw.mkdir(parents=True)
    _write_parent(raw / "sweephb_hb_fd.sweep")
    _write_point(raw / "sweephb-000_hb.fd.pss_hb")
    _write_point(raw / "sweephb-001_hb.fd.pss_hb", output=("(2 0)", "(0 2)", "(0.5 0)"))
    source = tmp_path / "source.json"
    required = ["sweephb_hb_fd.sweep", "sweephb-000_hb.fd.pss_hb", "sweephb-001_hb.fd.pss_hb"]
    _dump(source, {"status": "completed", "tests": {"hb_swing_thd": {"status": "completed", "raw_psf": str(raw), "required_raw_files": required}}})
    spec = tmp_path / "spec.json"
    _dump(
        spec,
        {
            "schema_version": "0.1",
            "kind": "spectre_hb_psf_extraction_spec",
            "test_name": "hb_swing_thd",
            "parent_result_file": "sweephb_hb_fd.sweep",
            "sweep": {"name": "input_source_peak", "raw_key": "Vin", "unit": "Vpeak"},
            "point_result_file_pattern": "sweephb-*_hb.fd.pss_hb",
            "frequency_key": "freq",
            "signals": [
                {"name": "loaded_output_voltage", "raw_key": "VOUT", "unit": "Vpeak", "multiplier": 1},
                {"name": "load_entering_current", "raw_key": "RLOAD:p", "unit": "Apeak", "multiplier": -1},
            ],
        },
    )
    return source, spec, raw


def _run(tmp_path: Path, source: Path, spec: Path, raw: Path, name: str = "out") -> dict:
    return run_hb_extraction(source_manifest=source, psf_root=raw, spec_path=spec, output_dir=tmp_path / name, cli_path=CLI)


def test_extracts_long_form_spectrum_without_circuit_metrics(tmp_path: Path) -> None:
    source, spec, raw = _base_inputs(tmp_path)
    record = _run(tmp_path, source, spec, raw)
    assert record["status"] == "completed"
    with (tmp_path / "out" / "hb_spectrum.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 12
    fundamental = next(row for row in rows if row["sweep_index"] == "0" and row["signal_name"] == "loaded_output_voltage" and row["harmonic_index"] == "1")
    assert float(fundamental["magnitude"]) == pytest.approx(1.0)
    assert float(fundamental["phase_deg"]) == pytest.approx(90.0)
    load_current = next(row for row in rows if row["sweep_index"] == "0" and row["signal_name"] == "load_entering_current" and row["harmonic_index"] == "1")
    assert float(load_current["real"]) == pytest.approx(-0.2)
    zero = next(row for row in rows if row["signal_name"] == "loaded_output_voltage" and row["sweep_index"] == "0" and row["harmonic_index"] == "2")
    assert zero["phase_deg"] == ""
    assert zero["status"] == "zero_signal"
    assert not any(key in record for key in ("thd", "swing", "gain", "power", "op1db"))


def test_hashes_source_spec_every_raw_file_and_processing_code(tmp_path: Path) -> None:
    source, spec, raw = _base_inputs(tmp_path)
    record = _run(tmp_path, source, spec, raw)
    assert record["inputs"]["source_manifest"]["sha256"] == _sha256(source)
    assert record["inputs"]["spec"]["sha256"] == _sha256(spec)
    assert len(record["inputs"]["raw_files"]) == 3
    for identity in [*record["inputs"]["raw_files"], *record["processing_code"].values(), record["output"]]:
        assert identity["sha256"] == _sha256(Path(identity["path"]))


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        (lambda source, spec: source.update(status="failed"), "source manifest status"),
        (lambda source, spec: source["tests"]["hb_swing_thd"].update(status="failed"), "source test status"),
        (lambda source, spec: spec.update(unexpected=True), "requires exactly fields"),
        (lambda source, spec: spec.update(point_result_file_pattern="../*.pss_hb"), "must be relative"),
        (lambda source, spec: spec["signals"][0].update(multiplier=0), "finite and nonzero"),
    ],
)
def test_rejects_invalid_provenance_and_specs(tmp_path: Path, mutation, message: str) -> None:
    source_path, spec_path, raw = _base_inputs(tmp_path)
    source = json.loads(source_path.read_text())
    spec = json.loads(spec_path.read_text())
    mutation(source, spec)
    _dump(source_path, source)
    _dump(spec_path, spec)
    record = _run(tmp_path, source_path, spec_path, raw)
    assert record["status"] == "failed"
    assert message in record["error"]["message"]
    assert not (tmp_path / "out" / "hb_spectrum.csv").exists()


def test_rejects_noncontiguous_points_parent_mismatch_and_grid_drift(tmp_path: Path) -> None:
    source, spec, raw = _base_inputs(tmp_path)
    (raw / "sweephb-001_hb.fd.pss_hb").rename(raw / "sweephb-002_hb.fd.pss_hb")
    record = _run(tmp_path, source, spec, raw, "indices")
    assert record["status"] == "failed"
    assert "contiguous" in record["error"]["message"]

    source, spec, raw = _base_inputs(tmp_path / "parent")
    _write_parent(raw / "sweephb_hb_fd.sweep", ("1e-3",))
    record = _run(tmp_path, source, spec, raw, "parent-mismatch")
    assert "length does not match" in record["error"]["message"]

    source, spec, raw = _base_inputs(tmp_path / "grid")
    _write_point(raw / "sweephb-001_hb.fd.pss_hb", frequencies=("0", "140e9", "281e9"))
    record = _run(tmp_path, source, spec, raw, "grid-drift")
    assert record["status"] == "failed"
    assert "0, Fin, 2Fin" in record["error"]["message"]


def test_rejects_missing_signal_length_mismatch_and_nonfinite(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source, spec_path, raw = _base_inputs(tmp_path)
    spec = json.loads(spec_path.read_text())
    spec["signals"][0]["raw_key"] = "MISSING"
    _dump(spec_path, spec)
    missing = _run(tmp_path, source, spec_path, raw, "missing")
    assert "required raw key" in missing["error"]["message"]

    spec["signals"][0]["raw_key"] = "VOUT"
    _dump(spec_path, spec)
    original = hb_parser.read_psf_ascii

    def mismatched(path: Path):
        data = original(path)
        if path.name.endswith("pss_hb"):
            data["VOUT"] = data["VOUT"][:-1]
        return data

    monkeypatch.setattr(hb_parser, "read_psf_ascii", mismatched)
    mismatch = _run(tmp_path, source, spec_path, raw, "mismatch")
    assert "vector lengths differ" in mismatch["error"]["message"]


def test_existing_output_directory_is_untouched(tmp_path: Path) -> None:
    source, spec, raw = _base_inputs(tmp_path)
    output = tmp_path / "existing"
    output.mkdir()
    marker = output / "keep.txt"
    marker.write_text("unchanged", encoding="ascii")
    with pytest.raises(FileExistsError, match="refusing to overwrite"):
        _run(tmp_path, source, spec, raw, "existing")
    assert marker.read_text() == "unchanged"
