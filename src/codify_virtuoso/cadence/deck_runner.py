"""Run a matrix of edited decks (case x test) as retained standalone Spectre jobs.

The run root holds one folder per case, one per test inside it, each with the
deck that ran (`netlist/input.scs`), the Spectre logs and the raw PSF. A failed
or timed-out test is a result and stays; nothing is retried. A run root that
already exists is refused unless the caller names it as the one replaceable
default run of its experiment.

Every case manifest uses the coordinate-manifest shape (`tests.<name>.status`
and `raw_psf`), so a consuming project's extraction layer reads a deck case the
same way it reads an optimizer coordinate.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
import json
import os
from pathlib import Path
import re
import shutil
from typing import Any

from ..config import ProjectConfig
from .standalone_spectre_runner import DEFAULT_TIMEOUT_S, execute_spectre_deck, sha256


KIND = "deck_experiment_run_v1"
CASE_KIND = "deck_experiment_case_v1"
DECK_NAME = "input.scs"
_IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


@dataclass(frozen=True)
class Runtime:
    cshrc: Path
    pdk_runtime_csh: Path
    model_root: Path
    beol_stack: str


def runtime_from_config(config: ProjectConfig) -> Runtime:
    """The Spectre runtime the project declares; the Cadence C-shell file comes from the configured env variable."""
    cshrc_value = os.environ.get(config.spectre.cadence_cshrc_env)
    if not cshrc_value:
        raise RuntimeError("required Cadence shell environment variable is unset: {}".format(config.spectre.cadence_cshrc_env))
    runtime_csh = config.spectre.pdk_runtime_csh
    if not runtime_csh.is_file() or not os.access(runtime_csh, os.R_OK):
        raise FileNotFoundError("configured PDK runtime C-shell fragment is missing or unreadable: {}".format(runtime_csh))
    return Runtime(Path(cshrc_value), runtime_csh, config.spectre.model_root, config.spectre.beol_stack)


def _identifier(value: str, field: str) -> str:
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise ValueError("{} must be one simple identifier, got {!r}".format(field, value))
    return value


def write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=False) + "\n", encoding="utf-8")


def _run_one(job: tuple[Path, str, str, str, dict[str, Any]]) -> tuple[str, str, dict[str, Any]]:
    target, case, test, text, settings = job
    deck = target / "netlist" / DECK_NAME
    deck.parent.mkdir(parents=True)
    deck.write_text(text, encoding="utf-8")
    try:
        record = execute_spectre_deck(deck=deck, target=target, **settings)
    except Exception as error:  # an unrunnable job is a result too; the matrix continues
        record = {"status": "simulation_failed", "rendered_deck": str(deck), "rendered_deck_sha256": sha256(deck),
                  "error": "{}: {}".format(type(error).__name__, error)}
    write_json(target / "record.json", record)
    return case, test, record


def run_cases(*, run_root: Path, source: dict[str, Any], cases: dict[str, dict[str, Any]], runtime: Runtime,
              required_raw_files: dict[str, list[str]], workers: int = 4, timeout_s: int = DEFAULT_TIMEOUT_S,
              replace: bool = False, processing_code: Path | None = None) -> dict[str, Any]:
    """Run every (case, test) deck and write the run and case manifests.

    `cases[case]` holds `decks` ({test: deck text}) plus whatever documents the case: `edits` as declared and
    `parameters` as resolved. `source` is the caller's identity record of the decks the edits started from.
    """
    for case, item in cases.items():
        _identifier(case, "case")
        if not isinstance(item.get("decks"), dict) or not item["decks"]:
            raise ValueError("case {} declares no decks".format(case))
        for test in item["decks"]:
            _identifier(test, "test")
            if test not in required_raw_files:
                raise ValueError("test {} has no required_raw_files entry".format(test))
    if workers < 1:
        raise ValueError("workers must be at least 1")
    if run_root.exists():
        if not replace:
            raise FileExistsError("run root exists; a new experiment takes a new run identity: {}".format(run_root))
        shutil.rmtree(run_root)   # only the caller-named replaceable default run, never another path
    run_root.mkdir(parents=True)

    settings = {"cshrc": runtime.cshrc, "pdk_runtime_csh": runtime.pdk_runtime_csh, "model_root": runtime.model_root,
                "beol_stack": runtime.beol_stack, "timeout_s": timeout_s}
    manifest: dict[str, Any] = {
        "kind": KIND, "schema_version": "0.1", "status": "running", "run_root": str(run_root),
        "started_at_utc": datetime.now(UTC).isoformat(), "source": source,
        "runtime": {**asdict(runtime), "cshrc": str(runtime.cshrc), "pdk_runtime_csh": str(runtime.pdk_runtime_csh),
                    "pdk_runtime_csh_sha256": sha256(runtime.pdk_runtime_csh), "model_root": str(runtime.model_root)},
        "workers": workers, "timeout_s": timeout_s, "required_raw_files": required_raw_files,
        "processing_code": {"path": str(processing_code), "sha256": sha256(processing_code)} if processing_code else None,
        "cases": {case: {"edits": item.get("edits", []), "parameters": item.get("parameters", {}),
                         "tests": {test: "pending" for test in item["decks"]}} for case, item in cases.items()},
    }
    write_json(run_root / "manifest.json", manifest)

    jobs = [(run_root / case / test, case, test, text, {**settings, "required_raw_files": required_raw_files[test]})
            for case, item in cases.items() for test, text in item["decks"].items()]
    records: dict[str, dict[str, dict[str, Any]]] = {case: {} for case in cases}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for case, test, record in pool.map(_run_one, jobs):
            records[case][test] = record

    for case, item in cases.items():
        tests = {test: {"status": record["status"], "raw_psf": record.get("raw_psf"), **{k: v for k, v in record.items()
                                                                                        if k not in ("status", "raw_psf")}}
                 for test, record in records[case].items()}
        status = "completed" if all(t["status"] == "completed" for t in tests.values()) else "simulation_failed"
        write_json(run_root / case / "manifest.json",
                   {"kind": CASE_KIND, "schema_version": "0.1", "case": case, "status": status,
                    "edits": item.get("edits", []), "parameters": item.get("parameters", {}), "tests": tests})
        manifest["cases"][case]["status"] = status
        manifest["cases"][case]["tests"] = {test: t["status"] for test, t in tests.items()}
    manifest["status"] = "completed" if all(c["status"] == "completed" for c in manifest["cases"].values()) else "simulation_failed"
    manifest["finished_at_utc"] = datetime.now(UTC).isoformat()
    write_json(run_root / "manifest.json", manifest)
    return manifest


def case_manifests(run_root: Path) -> dict[str, dict[str, Any]]:
    """Every case manifest of a finished or running run, by case name."""
    manifest = json.loads((run_root / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("kind") != KIND:
        raise ValueError("not a deck-experiment run: {}".format(run_root))
    out = {}
    for case in manifest["cases"]:
        path = run_root / case / "manifest.json"
        if path.is_file():
            out[case] = json.loads(path.read_text(encoding="utf-8"))
    return out
