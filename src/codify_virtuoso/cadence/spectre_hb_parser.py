"""Extract declared harmonic-balance spectra from an explicit PSF-ASCII root."""

from __future__ import annotations

import csv
from datetime import UTC, datetime
import hashlib
import json
import math
from numbers import Number
from pathlib import Path
import re
from typing import Any

import virtuoso_bridge.spectre.parsers as bridge_parsers
import virtuoso_bridge.spectre.psf as bridge_psf
from virtuoso_bridge.spectre.psf import read_psf_ascii, result_file, vector


SCHEMA_VERSION = "0.1"
SPEC_KIND = "spectre_hb_psf_extraction_spec"
MANIFEST_KIND = "spectre_hb_psf_extraction"
CSV_COLUMNS = (
    "sweep_index",
    "sweep_value",
    "sweep_unit",
    "harmonic_index",
    "frequency_hz",
    "signal_name",
    "raw_key",
    "unit",
    "real",
    "imag",
    "magnitude",
    "phase_deg",
    "status",
)
_GLOB_CHARACTERS = frozenset("?[]")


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


def _require_exact_fields(value: dict[str, Any], expected: set[str], label: str) -> None:
    if set(value) != expected:
        raise ValueError("{} requires exactly fields {}".format(label, sorted(expected)))


def _require_nonempty_string(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("{} must be a nonempty string".format(field))
    return value


def _literal_result_filename(value: object, field: str) -> str:
    filename = _require_nonempty_string(value, field)
    path = Path(filename)
    if path.is_absolute() or ".." in path.parts or any(char in filename for char in "*?[]"):
        raise ValueError("{} must be a literal relative path below the PSF root".format(field))
    return filename


def _point_pattern(value: object) -> tuple[str, re.Pattern[str]]:
    pattern = _require_nonempty_string(value, "point_result_file_pattern")
    path = Path(pattern)
    if path.is_absolute() or ".." in path.parts or pattern.count("*") != 1:
        raise ValueError("point_result_file_pattern must be relative and contain exactly one *")
    if any(char in pattern for char in _GLOB_CHARACTERS):
        raise ValueError("point_result_file_pattern supports only one * metacharacter")
    expression = re.compile("^" + re.escape(pattern).replace(r"\*", r"(\d+)") + "$")
    return pattern, expression


def _validate_signal(value: object, index: int) -> dict[str, Any]:
    label = "signals[{}]".format(index)
    if not isinstance(value, dict):
        raise ValueError("{} must be an object".format(label))
    _require_exact_fields(value, {"name", "raw_key", "unit", "multiplier"}, label)
    multiplier = value["multiplier"]
    if isinstance(multiplier, bool) or not isinstance(multiplier, Number):
        raise ValueError("{}.multiplier must be numeric".format(label))
    multiplier = float(multiplier)
    if not math.isfinite(multiplier) or multiplier == 0.0:
        raise ValueError("{}.multiplier must be finite and nonzero".format(label))
    return {
        "name": _require_nonempty_string(value["name"], label + ".name"),
        "raw_key": _require_nonempty_string(value["raw_key"], label + ".raw_key"),
        "unit": _require_nonempty_string(value["unit"], label + ".unit"),
        "multiplier": multiplier,
    }


def _validate_spec(spec: dict[str, Any]) -> dict[str, Any]:
    expected = {
        "schema_version",
        "kind",
        "test_name",
        "parent_result_file",
        "sweep",
        "point_result_file_pattern",
        "frequency_key",
        "signals",
    }
    _require_exact_fields(spec, expected, "HB extraction spec")
    if spec["schema_version"] != SCHEMA_VERSION or spec["kind"] != SPEC_KIND:
        raise ValueError("unsupported HB extraction spec schema or kind")
    sweep = spec["sweep"]
    if not isinstance(sweep, dict):
        raise ValueError("sweep must be an object")
    _require_exact_fields(sweep, {"name", "raw_key", "unit"}, "sweep")
    pattern, expression = _point_pattern(spec["point_result_file_pattern"])
    signals = spec["signals"]
    if not isinstance(signals, list) or not signals:
        raise ValueError("HB extraction spec requires a nonempty signals list")
    checked_signals = [_validate_signal(value, index) for index, value in enumerate(signals)]
    names = [value["name"] for value in checked_signals]
    if len(names) != len(set(names)):
        raise ValueError("HB signal names must be unique")
    return {
        "test_name": _require_nonempty_string(spec["test_name"], "test_name"),
        "parent_result_file": _literal_result_filename(spec["parent_result_file"], "parent_result_file"),
        "sweep": {
            "name": _require_nonempty_string(sweep["name"], "sweep.name"),
            "raw_key": _require_nonempty_string(sweep["raw_key"], "sweep.raw_key"),
            "unit": _require_nonempty_string(sweep["unit"], "sweep.unit"),
        },
        "point_result_file_pattern": pattern,
        "point_expression": expression,
        "frequency_key": _require_nonempty_string(spec["frequency_key"], "frequency_key"),
        "signals": checked_signals,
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


def _real_vector(data: dict[str, Any], raw_key: str, label: str) -> list[float]:
    values = vector(data, raw_key)
    if any(value.imag != 0.0 for value in values):
        raise ValueError("{} must be real".format(label))
    return [value.real for value in values]


def _point_files(psf_root: Path, pattern: str, expression: re.Pattern[str]) -> list[Path]:
    resolved_root = psf_root.resolve(strict=True)
    indexed: list[tuple[int, Path]] = []
    for path in psf_root.rglob(pattern):
        if not path.is_file():
            continue
        resolved = path.resolve(strict=True)
        if not resolved.is_relative_to(resolved_root):
            raise ValueError("HB point file escapes raw PSF root: {}".format(path))
        relative = path.relative_to(psf_root).as_posix()
        match = expression.fullmatch(relative)
        if match:
            indexed.append((int(match.group(1)), resolved))
    indexed.sort()
    if not indexed:
        raise ValueError("no HB point files match {}".format(pattern))
    indices = [index for index, _ in indexed]
    if indices != list(range(len(indices))):
        raise ValueError("HB point indices must be contiguous starting at zero: {}".format(indices))
    return [path for _, path in indexed]


def _validate_source(
    source: dict[str, Any], contract: dict[str, Any], psf_root: Path, point_files: list[Path]
) -> None:
    if source.get("status") != "completed":
        raise ValueError("source manifest status must be completed")
    tests = source.get("tests")
    test_name = contract["test_name"]
    if not isinstance(tests, dict) or test_name not in tests:
        raise ValueError("source manifest lacks declared test {}".format(test_name))
    test = tests[test_name]
    if not isinstance(test, dict) or test.get("status") != "completed":
        raise ValueError("source test status must be completed")
    declared_root = test.get("raw_psf")
    if not isinstance(declared_root, str) or Path(declared_root).resolve() != psf_root:
        raise ValueError("PSF root does not match source manifest raw_psf")
    required = test.get("required_raw_files")
    expected = [contract["parent_result_file"], *[path.name for path in point_files]]
    if not isinstance(required, list) or not all(name in required for name in expected):
        raise ValueError("source test does not require every declared HB raw file")


def _validate_harmonic_grid(frequencies: list[float]) -> float:
    if len(frequencies) < 2 or frequencies[0] != 0.0 or frequencies[1] <= 0.0:
        raise ValueError("HB frequency grid must begin with 0 and one positive fundamental")
    fundamental = frequencies[1]
    for index, frequency in enumerate(frequencies):
        expected = index * fundamental
        if not math.isclose(frequency, expected, rel_tol=1e-12, abs_tol=max(1e-9, fundamental * 1e-15)):
            raise ValueError("HB frequency grid is not 0, Fin, 2Fin, ... at index {}".format(index))
    return fundamental


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="ascii", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def run_hb_extraction(
    *, source_manifest: Path, psf_root: Path, spec_path: Path, output_dir: Path, cli_path: Path
) -> dict[str, Any]:
    """Run one failure-retaining, metric-neutral HB extraction."""
    output_dir = output_dir.resolve()
    if output_dir.exists():
        raise FileExistsError("refusing to overwrite extraction directory: {}".format(output_dir))
    output_dir.mkdir(parents=True)
    manifest_path = output_dir / "manifest.json"
    product_path = output_dir / "hb_spectrum.csv"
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
            "magnitude": "abs(signal)",
            "phase_deg": "atan2(imag(signal), real(signal)) * 180 / pi",
        },
        "limitations": [
            "Extracts declared HB phasors without deriving circuit metrics.",
            "Does not calculate THD, swing, gain, power, compression, or pass/fail.",
            "Supports PSF-ASCII decoded by virtuoso_bridge only.",
        ],
    }
    _write_json(manifest_path, record)
    try:
        source = _read_json_object(source_manifest, "source manifest")
        record["inputs"]["source_manifest"].update(
            {"sha256": _sha256(source_manifest), "declared_status": source.get("status")}
        )
        spec = _read_json_object(spec_path, "HB extraction spec")
        record["inputs"]["spec"].update(
            {"sha256": _sha256(spec_path), "schema_version": spec.get("schema_version"), "kind": spec.get("kind")}
        )
        contract = _validate_spec(spec)
        parent = result_file(psf_root, contract["parent_result_file"]).resolve(strict=True)
        points = _point_files(psf_root, contract["point_result_file_pattern"], contract["point_expression"])
        _validate_source(source, contract, psf_root, points)
        record["inputs"]["raw_files"] = [
            {"declared_result_file": contract["parent_result_file"], **_file_identity(parent)},
            *[
                {"declared_result_file": path.name, "sweep_index": index, **_file_identity(path)}
                for index, path in enumerate(points)
            ],
        ]
        sweep_values = _real_vector(
            read_psf_ascii(parent), contract["sweep"]["raw_key"], "HB parent sweep"
        )
        if len(sweep_values) != len(points):
            raise ValueError("HB parent sweep length does not match point-file count")

        rows: list[dict[str, Any]] = []
        reference_grid: list[float] | None = None
        zero_count = 0
        fundamental = 0.0
        for sweep_index, (sweep_value, point) in enumerate(zip(sweep_values, points)):
            data = read_psf_ascii(point)
            frequencies = _real_vector(data, contract["frequency_key"], "HB frequency grid")
            fundamental = _validate_harmonic_grid(frequencies)
            if reference_grid is None:
                reference_grid = frequencies
            elif frequencies != reference_grid:
                raise ValueError("HB point files do not have identical harmonic grids")
            for signal in contract["signals"]:
                values = vector(data, signal["raw_key"])
                if len(values) != len(frequencies):
                    raise ValueError("HB signal and frequency vector lengths differ: {}".format(signal["name"]))
                for harmonic_index, (frequency, raw_value) in enumerate(zip(frequencies, values)):
                    value = raw_value * signal["multiplier"]
                    if not math.isfinite(value.real) or not math.isfinite(value.imag):
                        raise ValueError("transformed HB signal is non-finite: {}".format(signal["name"]))
                    magnitude = abs(value)
                    if value == 0j:
                        phase = None
                        status = "zero_signal"
                        zero_count += 1
                    else:
                        phase = math.degrees(math.atan2(value.imag, value.real))
                        status = "ok"
                    rows.append(
                        {
                            "sweep_index": sweep_index,
                            "sweep_value": sweep_value,
                            "sweep_unit": contract["sweep"]["unit"],
                            "harmonic_index": harmonic_index,
                            "frequency_hz": frequency,
                            "signal_name": signal["name"],
                            "raw_key": signal["raw_key"],
                            "unit": signal["unit"],
                            "real": value.real,
                            "imag": value.imag,
                            "magnitude": magnitude,
                            "phase_deg": phase,
                            "status": status,
                        }
                    )
        _write_csv(product_path, rows)
        record.update(
            {
                "status": "completed",
                "finished_at_utc": _utc_now(),
                "sweep": contract["sweep"],
                "frequency_key": contract["frequency_key"],
                "fundamental_frequency_hz": fundamental,
                "signals": contract["signals"],
                "counts": {
                    "sweep_points": len(points),
                    "harmonics_per_signal": len(reference_grid or []),
                    "signals": len(contract["signals"]),
                    "rows": len(rows),
                    "ok": len(rows) - zero_count,
                    "zero_signal": zero_count,
                },
                "output": _file_identity(product_path),
            }
        )
    except Exception as error:
        product_path.unlink(missing_ok=True)
        record.update(
            {"status": "failed", "finished_at_utc": _utc_now(), "error": {"type": type(error).__name__, "message": str(error)}}
        )
    _write_json(manifest_path, record)
    return record
