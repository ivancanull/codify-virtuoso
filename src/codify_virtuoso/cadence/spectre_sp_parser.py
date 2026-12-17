"""Extract one native two-port S matrix from an explicit PSF-ASCII root."""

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
SPEC_KIND = "spectre_sp_psf_extraction_spec"
MANIFEST_KIND = "spectre_sp_psf_extraction"
S_PARAMETER_ORDER = ("S11", "S21", "S12", "S22")
CSV_COLUMNS = ("frequency_hz",) + tuple(
    column
    for name in S_PARAMETER_ORDER
    for column in (
        "{}_real".format(name.lower()),
        "{}_imag".format(name.lower()),
        "{}_magnitude".format(name.lower()),
        "{}_phase_deg".format(name.lower()),
        "{}_magnitude_db".format(name.lower()),
    )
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


def _require_exact_fields(value: dict[str, Any], expected: set[str], label: str) -> None:
    if set(value) != expected:
        raise ValueError("{} requires exactly fields {}".format(label, sorted(expected)))


def _validate_result_filename(value: object) -> str:
    filename = _require_nonempty_string(value, "result_file")
    path = Path(filename)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError("result_file must be a literal relative path below the PSF root")
    if any(character in filename for character in _GLOB_CHARACTERS):
        raise ValueError("result_file must not contain glob metacharacters")
    return filename


def _validate_spec(spec: dict[str, Any]) -> dict[str, Any]:
    _require_exact_fields(
        spec,
        {
            "schema_version",
            "kind",
            "test_name",
            "result_file",
            "frequency_key",
            "s_parameters",
            "ports",
        },
        "SP extraction spec",
    )
    if spec["schema_version"] != SCHEMA_VERSION or spec["kind"] != SPEC_KIND:
        raise ValueError("unsupported SP extraction spec schema or kind")

    parameters = spec["s_parameters"]
    if not isinstance(parameters, dict) or set(parameters) != set(S_PARAMETER_ORDER):
        raise ValueError("s_parameters must declare exactly S11, S21, S12, and S22")
    raw_keys: dict[str, str] = {}
    for name in S_PARAMETER_ORDER:
        entry = parameters[name]
        if not isinstance(entry, dict):
            raise ValueError("s_parameters.{} must be an object".format(name))
        _require_exact_fields(entry, {"raw_key", "unit"}, "s_parameters.{}".format(name))
        if entry["unit"] != "1":
            raise ValueError("s_parameters.{} unit must be 1".format(name))
        raw_keys[name] = _require_nonempty_string(
            entry["raw_key"], "s_parameters.{}.raw_key".format(name)
        )
    if len(set(raw_keys.values())) != len(S_PARAMETER_ORDER):
        raise ValueError("S-parameter raw keys must be unique")

    ports = spec["ports"]
    if not isinstance(ports, list) or len(ports) != 2:
        raise ValueError("ports must contain exactly two ordered entries")
    checked_ports: list[dict[str, object]] = []
    for index, port in enumerate(ports):
        if not isinstance(port, dict):
            raise ValueError("ports[{}] must be an object".format(index))
        _require_exact_fields(port, {"name", "reference_impedance_ohm"}, "ports[{}]".format(index))
        impedance = float(port["reference_impedance_ohm"])
        if not math.isfinite(impedance) or impedance <= 0.0:
            raise ValueError("ports[{}] reference impedance must be finite and positive".format(index))
        checked_ports.append(
            {
                "name": _require_nonempty_string(port["name"], "ports[{}].name".format(index)),
                "reference_impedance_ohm": impedance,
            }
        )
    if checked_ports[0]["name"] == checked_ports[1]["name"]:
        raise ValueError("port names must be unique")

    return {
        "test_name": _require_nonempty_string(spec["test_name"], "test_name"),
        "result_file": _validate_result_filename(spec["result_file"]),
        "frequency_key": _require_nonempty_string(spec["frequency_key"], "frequency_key"),
        "s_parameters": raw_keys,
        "ports": checked_ports,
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


def _validate_source(source: dict[str, Any], contract: dict[str, Any], psf_root: Path) -> None:
    if source.get("status") != "completed":
        raise ValueError("source manifest status must be completed")
    tests = source.get("tests")
    if not isinstance(tests, dict) or contract["test_name"] not in tests:
        raise ValueError("source manifest lacks declared test {}".format(contract["test_name"]))
    test = tests[contract["test_name"]]
    if not isinstance(test, dict) or test.get("status") != "completed":
        raise ValueError("source test status must be completed")
    declared_root = test.get("raw_psf")
    if not isinstance(declared_root, str) or Path(declared_root).resolve() != psf_root:
        raise ValueError("PSF root does not match source manifest raw_psf")
    required = test.get("required_raw_files")
    if not isinstance(required, list) or contract["result_file"] not in required:
        raise ValueError("source test does not require declared SP result file")


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="ascii", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def run_sp_extraction(
    *,
    source_manifest: Path,
    psf_root: Path,
    spec_path: Path,
    output_dir: Path,
    cli_path: Path,
) -> dict[str, Any]:
    """Run one failure-retaining native two-port SP extraction."""
    output_dir = output_dir.resolve()
    if output_dir.exists():
        raise FileExistsError("refusing to overwrite extraction directory: {}".format(output_dir))
    output_dir.mkdir(parents=True)

    manifest_path = output_dir / "manifest.json"
    product_path = output_dir / "sparameters.csv"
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
            "magnitude": "abs(Sij(f))",
            "phase_deg": "atan2(imag(Sij(f)), real(Sij(f))) * 180 / pi",
            "magnitude_db": "20 * log10(abs(Sij(f)))",
        },
        "zero_policy": "For an exact complex zero, magnitude is 0 and phase/dB are blank.",
        "limitations": [
            "Extracts one native two-port S matrix from one explicit SP PSF root only.",
            "Does not interpolate, unwrap phase, renormalize ports, or export Touchstone.",
            "Does not derive Y parameters, gain, bandwidth, matching, or stability metrics.",
            "Supports PSF-ASCII decoded by virtuoso_bridge only.",
        ],
    }
    _write_json(manifest_path, record)

    try:
        source = _read_json_object(source_manifest, "source manifest")
        record["inputs"]["source_manifest"].update(
            {"sha256": _sha256(source_manifest), "declared_status": source.get("status")}
        )
        spec = _read_json_object(spec_path, "SP extraction spec")
        record["inputs"]["spec"].update(
            {
                "sha256": _sha256(spec_path),
                "schema_version": spec.get("schema_version"),
                "kind": spec.get("kind"),
            }
        )
        contract = _validate_spec(spec)
        _validate_source(source, contract, psf_root)

        raw_file = result_file(psf_root, contract["result_file"]).resolve(strict=True)
        record["inputs"]["raw_files"] = [
            {"declared_result_file": contract["result_file"], **_file_identity(raw_file)}
        ]
        data = read_psf_ascii(raw_file)
        frequencies = frequency_hz(data, contract["frequency_key"])
        if any(value <= 0.0 for value in frequencies):
            raise ValueError("SP frequencies must be positive")
        matrix = {
            name: vector(data, contract["s_parameters"][name]) for name in S_PARAMETER_ORDER
        }
        for name, values in matrix.items():
            if len(values) != len(frequencies):
                raise ValueError("SP frequency and {} vector lengths differ".format(name))

        zero_counts = {name: 0 for name in S_PARAMETER_ORDER}
        rows: list[dict[str, Any]] = []
        for index, frequency in enumerate(frequencies):
            row: dict[str, Any] = {"frequency_hz": frequency}
            for name in S_PARAMETER_ORDER:
                value = matrix[name][index]
                magnitude = abs(value)
                prefix = name.lower()
                if value == 0j:
                    phase: float | None = None
                    magnitude_db: float | None = None
                    zero_counts[name] += 1
                else:
                    phase = math.degrees(math.atan2(value.imag, value.real))
                    magnitude_db = 20.0 * math.log10(magnitude)
                    if not math.isfinite(phase) or not math.isfinite(magnitude_db):
                        raise ValueError("derived {} value is non-finite at row {}".format(name, index))
                row.update(
                    {
                        "{}_real".format(prefix): value.real,
                        "{}_imag".format(prefix): value.imag,
                        "{}_magnitude".format(prefix): magnitude,
                        "{}_phase_deg".format(prefix): phase,
                        "{}_magnitude_db".format(prefix): magnitude_db,
                    }
                )
            rows.append(row)

        _write_csv(product_path, rows)
        units = {"frequency_hz": "Hz"}
        for name in S_PARAMETER_ORDER:
            prefix = name.lower()
            units.update(
                {
                    "{}_real".format(prefix): "1",
                    "{}_imag".format(prefix): "1",
                    "{}_magnitude".format(prefix): "1",
                    "{}_phase_deg".format(prefix): "deg",
                    "{}_magnitude_db".format(prefix): "dB",
                }
            )
        record.update(
            {
                "status": "completed",
                "finished_at_utc": _utc_now(),
                "test_name": contract["test_name"],
                "frequency_key": contract["frequency_key"],
                "s_parameters": contract["s_parameters"],
                "ports": contract["ports"],
                "column_units": units,
                "counts": {"rows": len(rows), "exact_zeros": zero_counts},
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
