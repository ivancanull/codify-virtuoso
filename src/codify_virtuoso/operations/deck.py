"""Deck experiments: run a declared matrix of deck edits (cases x tests) and read a run back.

The cases file names the source decks (one per test), the raw files each test must produce, and
per case the tests to run and the edits to apply. Paths in it are relative to the file itself.
The run root is `<raw run root>/<run id>`. No circuit meaning is computed here.
"""

from __future__ import annotations

import json
from pathlib import Path

from ..cadence import deck_readout
from ..cadence.deck_edit import apply_edits, sha256_text
from ..cadence.deck_runner import run_cases, runtime_from_config
from ..config import ProjectConfig


CASES_KIND = "deck_experiment_cases_v1"


def load_cases(path: Path) -> dict:
    cases = json.loads(path.read_text(encoding="utf-8"))
    if cases.get("kind") != CASES_KIND or set(cases) != {"kind", "source", "cases"}:
        raise ValueError("cases file must have kind {} and exactly source and cases".format(CASES_KIND))
    source = cases["source"]
    if set(source) != {"decks", "required_raw_files"} or set(source["decks"]) != set(source["required_raw_files"]):
        raise ValueError("source declares decks and required_raw_files for the same tests")
    for name, item in cases["cases"].items():
        if set(item) - {"tests", "edits", "parameters"} or not item.get("tests"):
            raise ValueError("case {} declares tests, edits and optionally parameters".format(name))
        unknown = set(item["tests"]) - set(source["decks"])
        if unknown:
            raise ValueError("case {} names tests without a source deck: {}".format(name, sorted(unknown)))
        for edit in item.get("edits", []):
            if "tests" in edit and not (isinstance(edit["tests"], list) and edit["tests"] and set(edit["tests"]) <= set(item["tests"])):
                raise ValueError("case {}: an edit's tests must be a nonempty subset of the case's tests".format(name))
    return cases


def case_decks(texts: dict[str, str], item: dict) -> dict[str, str]:
    """Each test's deck with the case's edits applied; an edit carrying `tests` applies to those tests only
    (an analysis-sweep edit exists in one deck, not in the others)."""
    out = {}
    for test in item["tests"]:
        edits = [{k: v for k, v in edit.items() if k != "tests"} for edit in item.get("edits", [])
                 if "tests" not in edit or test in edit["tests"]]
        out[test] = apply_edits(texts[test], edits)
    return out


def plan_deck_cases(config: ProjectConfig, cases_path: Path, run_id: str) -> dict[str, object]:
    """Validate the cases file and every edit offline; name the run root."""
    declared = load_cases(cases_path)
    base = cases_path.resolve().parent
    decks = {test: (base / rel).resolve() for test, rel in declared["source"]["decks"].items()}
    texts = {test: path.read_text(encoding="utf-8") for test, path in decks.items()}
    for item in declared["cases"].values():
        case_decks(texts, item)
    return {
        "run_root": str(config.raw_run_root / run_id),
        "cases": {name: item["tests"] for name, item in declared["cases"].items()},
        "decks": {test: str(path) for test, path in decks.items()},
    }


def run_deck_cases(config: ProjectConfig, cases_path: Path, run_id: str, *, workers: int = 4,
                   timeout_s: int = 1800, replace: bool = False) -> dict[str, object]:
    from virtuoso_bridge.env import load_vb_env

    load_vb_env(config.bridge.env_file)   # exports the Cadence C-shell variable the runtime needs
    declared = load_cases(cases_path)
    base = cases_path.resolve().parent
    decks = {test: (base / rel).resolve() for test, rel in declared["source"]["decks"].items()}
    texts = {test: path.read_text(encoding="utf-8") for test, path in decks.items()}
    cases = {}
    for name, item in declared["cases"].items():
        cases[name] = {"edits": item.get("edits", []), "parameters": item.get("parameters", {}),
                       "decks": case_decks(texts, item)}
    source = {"cases_file": str(cases_path.resolve()),
              "cases_file_sha256": sha256_text(cases_path.read_text(encoding="utf-8")),
              "decks": {test: {"path": str(path), "sha256": sha256_text(texts[test])} for test, path in decks.items()}}
    manifest = run_cases(run_root=config.raw_run_root / run_id, source=source, cases=cases,
                         runtime=runtime_from_config(config), required_raw_files=declared["source"]["required_raw_files"],
                         workers=workers, timeout_s=timeout_s, replace=replace, processing_code=Path(__file__))
    return {"status": manifest["status"], "run_root": manifest["run_root"],
            "cases": {case: item["tests"] for case, item in manifest["cases"].items()}}


def read_deck_run(run_root: Path, output: Path, *, dc_test: str | None = None, oppoint_test: str | None = None,
                  instances: list[str] | None = None, fields: list[str] | None = None,
                  sweep_test: str | None = None) -> dict[str, object]:
    """Generic readout: status per case and test, DC scalars, device operating points, sweep inventory."""
    if output.exists():
        raise FileExistsError("output exists: {}".format(output))
    summary = deck_readout.run_summary(run_root)
    for item in summary["cases"].values():
        readout = {}
        for test, kind in ((dc_test, "dc"), (oppoint_test, "oppoints"), (sweep_test, "sweep")):
            if not test:
                continue
            if item["tests"].get(test) != "completed":
                readout[kind] = {"error": "test {} is {}".format(test, item["tests"].get(test, "absent"))}
                continue
            psf = Path(item["raw_psf"][test])
            try:
                if kind == "dc":
                    readout[kind] = deck_readout.dc_scalars(psf)
                elif kind == "oppoints":
                    readout[kind] = deck_readout.operating_points(psf, instances or [], fields or [])
                else:
                    readout[kind] = deck_readout.sweep_points(psf)
            except Exception as error:   # one unreadable test is reported in place; the run readout continues
                readout[kind] = {"error": "{}: {}".format(type(error).__name__, error)}
        item["readout"] = readout
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return {"status": summary["status"], "output": str(output),
            "cases": {case: item["tests"] for case, item in summary["cases"].items()}}
