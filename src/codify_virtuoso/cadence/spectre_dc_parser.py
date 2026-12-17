"""Extract declared finite DC scalars from one explicit PSF-ASCII root."""

from __future__ import annotations

from datetime import UTC, datetime
import hashlib
import json
import math
from numbers import Number
from pathlib import Path
from typing import Any

import virtuoso_bridge.spectre.parsers as bridge_parsers
import virtuoso_bridge.spectre.psf as bridge_psf
from virtuoso_bridge.spectre.psf import read_psf_ascii, result_file, scalar


SCHEMA_VERSION = "0.1"
SPEC_KIND = "spectre_dc_psf_extraction_spec"
MANIFEST_KIND = "spectre_dc_psf_extraction"
OUTPUT_KIND = "spectre_dc_operating_points"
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


def _validate_result_filename(value: object, field: str) -> str:
    filename = _require_nonempty_string(value, field)
    path = Path(filename)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError("{} must be a literal relative path below the PSF root".format(field))
    if any(character in filename for character in _GLOB_CHARACTERS):
        raise ValueError("{} must not contain glob metacharacters".format(field))
    return filename


def _require_exact_fields(value: dict[str, Any], expected: set[str], label: str) -> None:
    if set(value) != expected:
        raise ValueError("{} requires exactly fields {}".format(label, sorted(expected)))


def _validate_spec(spec: dict[str, Any]) -> list[dict[str, Any]]:
    _require_exact_fields(spec, {"schema_version", "kind", "signals"}, "DC extraction spec")
    if spec["schema_version"] != SCHEMA_VERSION or spec["kind"] != SPEC_KIND:
        raise ValueError("unsupported DC extraction spec schema or kind")
    signals = spec["signals"]
    if not isinstance(signals, list) or not signals:
        raise ValueError("DC extraction spec requires a nonempty signals list")

    names: set[str] = set()
    validated: list[dict[str, Any]] = []
    expected = {"name", "result_file", "raw_key", "unit", "multiplier"}
    for index, signal in enumerate(signals):
        label = "signals[{}]".format(index)
        if not isinstance(signal, dict):
            raise ValueError("{} must be an object".format(label))
        _require_exact_fields(signal, expected, label)
        name = _require_nonempty_string(signal["name"], label + ".name")
        if name in names:
            raise ValueError("DC signal names must be unique: {}".format(name))
        names.add(name)

        multiplier = signal["multiplier"]
        if isinstance(multiplier, bool) or not isinstance(multiplier, Number):
            raise ValueError("{}.multiplier must be numeric".format(label))
        multiplier = float(multiplier)
        if not math.isfinite(multiplier) or multiplier == 0.0:
            raise ValueError("{}.multiplier must be finite and nonzero".format(label))

        validated.append(
            {
                "name": name,
                "result_file": _validate_result_filename(signal["result_file"], label + ".result_file"),
                "raw_key": _require_nonempty_string(signal["raw_key"], label + ".raw_key"),
                "unit": _require_nonempty_string(signal["unit"], label + ".unit"),
                "multiplier": multiplier,
            }
        )
    return validated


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


def run_dc_extraction(
    *,
    source_manifest: Path,
    psf_root: Path,
    spec_path: Path,
    output_dir: Path,
    cli_path: Path,
) -> dict[str, Any]:
    """Run one failure-retaining DC extraction into a new directory."""
    output_dir = output_dir.resolve()
    if output_dir.exists():
        raise FileExistsError("refusing to overwrite extraction directory: {}".format(output_dir))
    output_dir.mkdir(parents=True)

    manifest_path = output_dir / "manifest.json"
    product_path = output_dir / "dc_operating_points.json"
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
        "formula": "value = raw_value * multiplier",
        "limitations": [
            "Extracts declared scalar values from one explicit DC PSF root only.",
            "Does not classify device regions, rank operating points, or derive acceptance criteria.",
            "Supports PSF-ASCII decoded by virtuoso_bridge only.",
        ],
    }
    _write_json(manifest_path, record)

    try:
        source = _read_json_object(source_manifest, "source manifest")
        record["inputs"]["source_manifest"].update(
            {"sha256": _sha256(source_manifest), "declared_status": source.get("status")}
        )
        spec = _read_json_object(spec_path, "DC extraction spec")
        record["inputs"]["spec"].update(
            {
                "sha256": _sha256(spec_path),
                "schema_version": spec.get("schema_version"),
                "kind": spec.get("kind"),
            }
        )
        signals = _validate_spec(spec)

        files: dict[str, Path] = {}
        for filename in dict.fromkeys(signal["result_file"] for signal in signals):
            files[filename] = result_file(psf_root, filename).resolve(strict=True)
        record["inputs"]["raw_files"] = [
            {"declared_result_file": filename, **_file_identity(path)}
            for filename, path in files.items()
        ]
        parsed = {filename: read_psf_ascii(path) for filename, path in files.items()}

        results: list[dict[str, Any]] = []
        for signal in signals:
            raw_value = scalar(parsed[signal["result_file"]], signal["raw_key"])
            value = raw_value * signal["multiplier"]
            if not math.isfinite(value):
                raise ValueError("transformed DC value is non-finite: {}".format(signal["name"]))
            results.append(
                {
                    **signal,
                    "raw_value": raw_value,
                    "value": value,
                    "source_file": _file_identity(files[signal["result_file"]]),
                }
            )

        _write_json(
            product_path,
            {"schema_version": SCHEMA_VERSION, "kind": OUTPUT_KIND, "signals": results},
        )
        record.update(
            {
                "status": "completed",
                "finished_at_utc": _utc_now(),
                "counts": {"signals": len(results)},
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
