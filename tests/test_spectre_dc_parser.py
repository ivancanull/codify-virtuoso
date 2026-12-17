"""Offline tests for the independent DC PSF-ASCII extraction contract."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

import codify_virtuoso.cadence.spectre_dc_parser as dc_parser
from codify_virtuoso.cadence.spectre_dc_parser import run_dc_extraction


CLI = Path(__file__).parents[1] / "scripts" / "spectre" / "parse_dc_psf.py"


def _dump(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="ascii")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_dc(path: Path, *, current: str = "-2.5e-3", voltage: str = "1.25") -> None:
    path.write_text(
        "HEADER\n"
        '"analysis type" "dc"\n'
        "VALUE\n"
        '"OUT" "V" {}\n'.format(voltage)
        + '"V1:p" "A" {}\n'.format(current)
        + "END\n",
        encoding="ascii",
    )


def _write_struct(path: Path) -> None:
    path.write_text(
        """HEADER
"analysis type" "info"
TYPE
"npn" STRUCT(
"gm" FLOAT DOUBLE PROP(
"units" "S"
)
"vbe" FLOAT DOUBLE PROP(
"units" "V"
)
) PROP(
"key" "inst"
)
VALUE
"I1.Q0.q" "npn" (
3.5e-2
8.1e-1
) PROP(
"model" "fixture"
)
END
""",
        encoding="ascii",
    )


def _base_inputs(tmp_path: Path) -> tuple[Path, Path, Path]:
    source = tmp_path / "source_manifest.json"
    spec = tmp_path / "dc_spec.json"
    raw = tmp_path / "raw" / "psf"
    raw.mkdir(parents=True)
    _dump(source, {"status": "simulation_failed", "run_id": "fixture-run"})
    _write_dc(raw / "dcOp.dc")
    _write_struct(raw / "dcOpInfo.info")
    _dump(
        spec,
        {
            "schema_version": "0.1",
            "kind": "spectre_dc_psf_extraction_spec",
            "signals": [
                {
                    "name": "supply_current",
                    "result_file": "dcOp.dc",
                    "raw_key": "V1:p",
                    "unit": "A",
                    "multiplier": -1.0,
                },
                {
                    "name": "device_gm",
                    "result_file": "dcOpInfo.info",
                    "raw_key": "I1.Q0.q:gm",
                    "unit": "S",
                    "multiplier": 1.0,
                },
            ],
        },
    )
    return source, spec, raw


def _run(tmp_path: Path, source: Path, spec: Path, raw: Path, name: str = "out") -> dict:
    return run_dc_extraction(
        source_manifest=source,
        psf_root=raw,
        spec_path=spec,
        output_dir=tmp_path / name,
        cli_path=CLI,
    )


def test_extracts_dc_and_struct_scalars_with_explicit_transform(tmp_path: Path) -> None:
    source, spec, raw = _base_inputs(tmp_path)
    record = _run(tmp_path, source, spec, raw)

    assert record["status"] == "completed"
    product = json.loads((tmp_path / "out" / "dc_operating_points.json").read_text())
    current, gm = product["signals"]
    assert current["raw_value"] == pytest.approx(-2.5e-3)
    assert current["multiplier"] == -1.0
    assert current["value"] == pytest.approx(2.5e-3)
    assert current["unit"] == "A"
    assert gm["raw_key"] == "I1.Q0.q:gm"
    assert gm["value"] == pytest.approx(3.5e-2)
    assert record["inputs"]["source_manifest"]["declared_status"] == "simulation_failed"
    assert record["counts"] == {"signals": 2}


def test_completed_manifest_hashes_every_input_and_processing_file(tmp_path: Path) -> None:
    source, spec, raw = _base_inputs(tmp_path)
    record = _run(tmp_path, source, spec, raw)

    assert record["inputs"]["source_manifest"]["sha256"] == _sha256(source)
    assert record["inputs"]["spec"]["sha256"] == _sha256(spec)
    assert {item["declared_result_file"] for item in record["inputs"]["raw_files"]} == {
        "dcOp.dc",
        "dcOpInfo.info",
    }
    for identity in [*record["inputs"]["raw_files"], *record["processing_code"].values(), record["output"]]:
        assert identity["sha256"] == _sha256(Path(identity["path"]))


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda spec: spec.update(extra=True), "requires exactly fields"),
        (lambda spec: spec["signals"].append(dict(spec["signals"][0])), "names must be unique"),
        (lambda spec: spec["signals"][0].update(multiplier=0), "finite and nonzero"),
        (lambda spec: spec["signals"][0].update(result_file="../dcOp.dc"), "literal relative path"),
        (lambda spec: spec["signals"][0].update(result_file="*.dc"), "glob metacharacters"),
    ],
)
def test_rejects_invalid_dc_specs(tmp_path: Path, change, message: str) -> None:
    source, spec_path, raw = _base_inputs(tmp_path)
    spec = json.loads(spec_path.read_text())
    change(spec)
    _dump(spec_path, spec)

    record = _run(tmp_path, source, spec_path, raw)
    assert record["status"] == "failed"
    assert message in record["error"]["message"]
    assert not (tmp_path / "out" / "dc_operating_points.json").exists()


def test_rejects_missing_and_duplicate_result_files(tmp_path: Path) -> None:
    source, spec, raw = _base_inputs(tmp_path)
    (raw / "dcOp.dc").unlink()
    missing = _run(tmp_path, source, spec, raw, "missing")
    assert missing["status"] == "failed"
    assert "found 0" in missing["error"]["message"]

    _write_dc(raw / "dcOp.dc")
    duplicate_dir = raw / "duplicate"
    duplicate_dir.mkdir()
    _write_dc(duplicate_dir / "dcOp.dc")
    duplicate = _run(tmp_path, source, spec, raw, "duplicate")
    assert duplicate["status"] == "failed"
    assert "found 2" in duplicate["error"]["message"]


def test_rejects_missing_complex_and_nonfinite_scalars_with_failed_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, spec_path, raw = _base_inputs(tmp_path)
    spec = json.loads(spec_path.read_text())
    spec["signals"] = [spec["signals"][0]]
    _dump(spec_path, spec)

    spec["signals"][0]["raw_key"] = "missing"
    _dump(spec_path, spec)
    missing = _run(tmp_path, source, spec_path, raw, "missing_key")
    assert missing["status"] == "failed"
    assert missing["inputs"]["raw_files"][0]["sha256"] == _sha256(raw / "dcOp.dc")
    assert not (tmp_path / "missing_key" / "dc_operating_points.json").exists()

    spec["signals"][0]["raw_key"] = "V1:p"
    _dump(spec_path, spec)
    monkeypatch.setattr(dc_parser, "read_psf_ascii", lambda path: {"V1:p": 1 + 2j})
    complex_record = _run(tmp_path, source, spec_path, raw, "complex")
    assert complex_record["status"] == "failed"
    assert "real scalar" in complex_record["error"]["message"]

    monkeypatch.setattr(dc_parser, "read_psf_ascii", lambda path: {"V1:p": float("inf")})
    nonfinite = _run(tmp_path, source, spec_path, raw, "nonfinite")
    assert nonfinite["status"] == "failed"
    assert "non-finite" in nonfinite["error"]["message"]


def test_existing_output_directory_is_untouched(tmp_path: Path) -> None:
    source, spec, raw = _base_inputs(tmp_path)
    output = tmp_path / "existing"
    output.mkdir()
    marker = output / "keep.txt"
    marker.write_text("unchanged", encoding="ascii")

    with pytest.raises(FileExistsError, match="refusing to overwrite"):
        _run(tmp_path, source, spec, raw, "existing")
    assert marker.read_text() == "unchanged"
    assert not (output / "manifest.json").exists()


def test_malformed_source_manifest_retains_failure(tmp_path: Path) -> None:
    source, spec, raw = _base_inputs(tmp_path)
    _dump(source, ["not", "an", "object"])

    record = _run(tmp_path, source, spec, raw)
    assert record["status"] == "failed"
    assert "source manifest must be a JSON object" in record["error"]["message"]
    assert (tmp_path / "out" / "manifest.json").is_file()
    assert not (tmp_path / "out" / "dc_operating_points.json").exists()
