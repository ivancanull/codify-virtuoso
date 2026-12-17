"""Extract one measured complex AC transfer from an explicit PSF-ASCII root."""

from __future__ import annotations

import csv
from datetime import UTC, datetime
import hashlib
import json
import math
from pathlib import Path
from typing import Any

import virtuoso_bridge.spectre.parsers as bridge_parsers
import virtuoso_bridge.spectre.psf as bridge_psf
from virtuoso_bridge.spectre.psf import frequency_hz, read_psf_ascii, result_file, vector


SCHEMA_VERSION = "0.1"
SPEC_KIND = "spectre_ac_transfer_psf_extraction_spec"
MANIFEST_KIND = "spectre_ac_transfer_psf_extraction"
CSV_COLUMNS = (
    "frequency_hz",
    "input_real",
    "input_imag",
    "output_real",
    "output_imag",
    "transfer_real",
    "transfer_imag",
    "transfer_magnitude",
    "transfer_phase_deg",
    "transfer_gain_db",
    "status",
)
_GLOB_CHARACTERS = frozenset("*?[]")


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_json(path: Path, value: object) -> None:
    path.write_text(
        json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="ascii",
    )


def _read_json_object(path: Path, label: str) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("{} must be a JSON object".format(label))
    return value


def _require_nonempty_string(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("{} must be a nonempty string".format(field))
    return value


def _validate_result_filename(value: object) -> str:
    filename = _require_nonempty_string(value, "result_file")
    path = Path(filename)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError("result_file must be a literal relative path below the PSF root")
    if any(character in filename for character in _GLOB_CHARACTERS):
        raise ValueError("result_file must not contain glob metacharacters")
    return filename


def _require_exact_fields(value: dict[str, Any], expected: set[str], label: str) -> None:
    if set(value) != expected:
        raise ValueError("{} requires exactly fields {}".format(label, sorted(expected)))


def _validate_endpoint(value: object, label: str) -> dict[str, str]:
    if not isinstance(value, dict):
        raise ValueError("{} must be an object".format(label))
    _require_exact_fields(value, {"name", "raw_key"}, label)
    return {
        "name": _require_nonempty_string(value["name"], label + ".name"),
        "raw_key": _require_nonempty_string(value["raw_key"], label + ".raw_key"),
    }


def _validate_spec(spec: dict[str, Any]) -> dict[str, Any]:
    expected = {
        "schema_version",
        "kind",
        "result_file",
        "frequency_key",
        "input",
        "output",
        "signal_unit",
        "transfer_name",
    }
    _require_exact_fields(spec, expected, "AC transfer extraction spec")
    if spec["schema_version"] != SCHEMA_VERSION or spec["kind"] != SPEC_KIND:
        raise ValueError("unsupported AC transfer extraction spec schema or kind")
    return {
        "result_file": _validate_result_filename(spec["result_file"]),
        "frequency_key": _require_nonempty_string(spec["frequency_key"], "frequency_key"),
        "input": _validate_endpoint(spec["input"], "input"),
        "output": _validate_endpoint(spec["output"], "output"),
        "signal_unit": _require_nonempty_string(spec["signal_unit"], "signal_unit"),
        "transfer_name": _require_nonempty_string(spec["transfer_name"], "transfer_name"),
    }


def _file_identity(path: Path) -> dict[str, str]:
    resolved = path.resolve(strict=True)
    return {"path": str(resolved), "sha256": _sha256(resolved)}


def _processing_code(cli_path: Path) -> dict[str, dict[str, str]]:
    return {
        "codify_module": _file_identity(Path(__file__)),
        "cli": _file_identity(cli_path),
        "bridge_psf_helper": _file_identity(Path(bridge_psf.__file__)),
        "bridge_psf_decoder": _file_identity(Path(bridge_parsers.__file__)),
    }


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="ascii", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def run_ac_transfer_extraction(
    *,
    source_manifest: Path,
    psf_root: Path,
    spec_path: Path,
    output_dir: Path,
    cli_path: Path,
) -> dict[str, Any]:
    """Run one failure-retaining AC transfer extraction into a new directory."""
    output_dir = output_dir.resolve()
    if output_dir.exists():
        raise FileExistsError("refusing to overwrite extraction directory: {}".format(output_dir))
    output_dir.mkdir(parents=True)

    manifest_path = output_dir / "manifest.json"
    product_path = output_dir / "ac_transfer.csv"
    source_manifest = source_manifest.resolve()
    spec_path = spec_path.resolve()
    psf_root = psf_root.resolve()
    record: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "kind": MANIFEST_KIND,
        "status": "running",
        "started_at_utc": _utc_now(),
        "inputs": {
            "source_manifest": {"path": str(source_manifest)},
            "spec": {"path": str(spec_path)},
            "psf_root": str(psf_root),
            "raw_files": [],
        },
        "processing_code": _processing_code(cli_path),
        "formulas": {
            "transfer": "H(f) = output(f) / input(f)",
            "magnitude": "abs(H(f))",
            "phase_deg": "atan2(imag(H(f)), real(H(f))) * 180 / pi",
            "gain_db": "20 * log10(abs(H(f)))",
        },
        "limitations": [
            "Extracts one measured transfer from one explicit AC PSF root only.",
            "Does not interpolate or unwrap phase.",
            "Does not derive DC gain, bandwidth, fT, fMax, Y/S parameters, capacitance, or stability.",
            "Supports PSF-ASCII decoded by virtuoso_bridge only.",
        ],
    }
    _write_json(manifest_path, record)

    try:
        source = _read_json_object(source_manifest, "source manifest")
        record["inputs"]["source_manifest"].update(
            {"sha256": _sha256(source_manifest), "declared_status": source.get("status")}
        )
        spec = _read_json_object(spec_path, "AC transfer extraction spec")
        record["inputs"]["spec"].update(
            {
                "sha256": _sha256(spec_path),
                "schema_version": spec.get("schema_version"),
                "kind": spec.get("kind"),
            }
        )
        contract = _validate_spec(spec)

        raw_file = result_file(psf_root, contract["result_file"]).resolve(strict=True)
        record["inputs"]["raw_files"] = [
            {"declared_result_file": contract["result_file"], **_file_identity(raw_file)}
        ]
        data = read_psf_ascii(raw_file)
        frequencies = frequency_hz(data, contract["frequency_key"])
        if any(value <= 0.0 for value in frequencies):
            raise ValueError("AC frequencies must be positive")
        measured_input = vector(data, contract["input"]["raw_key"])
        measured_output = vector(data, contract["output"]["raw_key"])
        if len(frequencies) != len(measured_input) or len(frequencies) != len(measured_output):
            raise ValueError("AC frequency, input, and output vector lengths differ")

        rows: list[dict[str, Any]] = []
        zero_count = 0
        for index, (frequency, input_value, output_value) in enumerate(
            zip(frequencies, measured_input, measured_output)
        ):
            if input_value == 0j:
                raise ValueError(
                    "AC input is exactly zero at row {} ({:.17g} Hz)".format(index, frequency)
                )
            transfer = output_value / input_value
            magnitude = abs(transfer)
            if output_value == 0j:
                phase: float | None = None
                gain: float | None = None
                status = "zero_transfer"
                zero_count += 1
            else:
                phase = math.degrees(math.atan2(transfer.imag, transfer.real))
                gain = 20.0 * math.log10(magnitude)
                if not math.isfinite(phase) or not math.isfinite(gain):
                    raise ValueError("derived AC transfer is non-finite at row {}".format(index))
                status = "ok"
            rows.append(
                {
                    "frequency_hz": frequency,
                    "input_real": input_value.real,
                    "input_imag": input_value.imag,
                    "output_real": output_value.real,
                    "output_imag": output_value.imag,
                    "transfer_real": transfer.real,
                    "transfer_imag": transfer.imag,
                    "transfer_magnitude": magnitude,
                    "transfer_phase_deg": phase,
                    "transfer_gain_db": gain,
                    "status": status,
                }
            )

        _write_csv(product_path, rows)
        record.update(
            {
                "status": "completed",
                "finished_at_utc": _utc_now(),
                "signals": {
                    "frequency_key": contract["frequency_key"],
                    "input": contract["input"],
                    "output": contract["output"],
                    "signal_unit": contract["signal_unit"],
                    "transfer_name": contract["transfer_name"],
                },
                "column_units": {
                    "frequency_hz": "Hz",
                    "input_real": contract["signal_unit"],
                    "input_imag": contract["signal_unit"],
                    "output_real": contract["signal_unit"],
                    "output_imag": contract["signal_unit"],
                    "transfer_real": "1",
                    "transfer_imag": "1",
                    "transfer_magnitude": "1",
                    "transfer_phase_deg": "deg",
                    "transfer_gain_db": "dB",
                    "status": "1",
                },
                "counts": {
                    "rows": len(rows),
                    "ok": len(rows) - zero_count,
                    "zero_transfer": zero_count,
                },
                "output": _file_identity(product_path),
            }
        )
    except Exception as error:
        product_path.unlink(missing_ok=True)
        record.update(
            {
                "status": "failed",
                "finished_at_utc": _utc_now(),
                "error": {"type": type(error).__name__, "message": str(error)},
            }
        )

    _write_json(manifest_path, record)
    return record
