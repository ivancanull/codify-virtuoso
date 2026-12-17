"""The deck runner retains every case/test, keeps failures, and refuses to overwrite a run."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import codify_virtuoso.cadence.standalone_spectre_runner as spectre_module
from codify_virtuoso.cadence.deck_runner import CASE_KIND, KIND, Runtime, case_manifests, run_cases


@pytest.fixture
def runtime(tmp_path: Path) -> Runtime:
    csh = tmp_path / "fixture_pdk_runtime.csh"
    csh.write_text("# fixture runtime\n", encoding="utf-8")
    return Runtime(cshrc=Path("/cadence.cshrc"), pdk_runtime_csh=csh, model_root=Path("/models"), beol_stack="fixture_stack")


@pytest.fixture
def fake_spectre(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Spectre stand-in: completes unless the deck says FAIL; writes the log and the one raw file."""
    seen: list[str] = []

    def fake_run(*args, **kwargs):
        netlist = Path(kwargs["cwd"])
        target = netlist.parent
        deck = (netlist / "input.scs").read_text(encoding="utf-8")
        seen.append(deck)
        logs, raw = target / "logs", target / "raw" / "psf"
        logs.mkdir(parents=True, exist_ok=True)
        raw.mkdir(parents=True, exist_ok=True)
        errors = 1 if "FAIL" in deck else 0
        (logs / "spectre.out").write_text("spectre completes with {} errors\n".format(errors), encoding="utf-8")
        if not errors:
            (raw / "dcOp.dc").write_text("PSF", encoding="utf-8")
        return SimpleNamespace(returncode=errors, stdout="", stderr="")

    monkeypatch.setattr(spectre_module.subprocess, "run", fake_run)
    return seen


def test_run_cases_writes_layout_and_manifests_and_keeps_failures(tmp_path: Path, runtime: Runtime, fake_spectre: list[str]) -> None:
    root = tmp_path / "raw" / "deck-fixture-default"
    cases = {"nominal_27C": {"edits": [{"kind": "corner", "section": "nom", "temperature": 27}], "parameters": {"temperature": 27},
                             "decks": {"dc_op": "parameters temperature=27\n", "sp_4port": "sp sp\n"}},
             "slow_125C": {"edits": [], "parameters": {"temperature": 125}, "decks": {"dc_op": "FAIL\n"}}}
    manifest = run_cases(run_root=root, source={"decks": {"dc_op": "frozen/dc_op/input.scs"}}, cases=cases, runtime=runtime,
                         required_raw_files={"dc_op": ["dcOp.dc"], "sp_4port": ["dcOp.dc"]}, workers=2, timeout_s=10)

    assert manifest["kind"] == KIND and manifest["status"] == "simulation_failed"
    assert manifest["cases"]["nominal_27C"]["status"] == "completed"
    assert manifest["cases"]["slow_125C"] == {"edits": [], "parameters": {"temperature": 125}, "tests": {"dc_op": "simulation_failed"},
                                              "status": "simulation_failed"}
    assert (root / "nominal_27C" / "dc_op" / "netlist" / "input.scs").read_text() == "parameters temperature=27\n"
    assert (root / "nominal_27C" / "sp_4port" / "raw" / "psf" / "dcOp.dc").is_file()
    assert (root / "slow_125C" / "dc_op" / "logs" / "spectre.out").is_file()   # the failure's evidence stays
    assert len(fake_spectre) == 3

    on_disk = json.loads((root / "manifest.json").read_text())
    assert on_disk["status"] == "simulation_failed" and on_disk["runtime"]["beol_stack"] == "fixture_stack"
    case = case_manifests(root)["nominal_27C"]
    assert case["kind"] == CASE_KIND and case["status"] == "completed"
    assert case["tests"]["dc_op"]["status"] == "completed"
    assert case["tests"]["dc_op"]["raw_psf"] == str(root / "nominal_27C" / "dc_op" / "raw" / "psf")
    assert case["tests"]["dc_op"]["rendered_deck_sha256"]


def test_existing_run_root_is_refused_unless_declared_replaceable(tmp_path: Path, runtime: Runtime, fake_spectre: list[str]) -> None:
    root = tmp_path / "raw" / "deck-fixture-default"
    cases = {"c": {"decks": {"dc_op": "x\n"}}}
    required = {"dc_op": ["dcOp.dc"]}
    run_cases(run_root=root, source={}, cases=cases, runtime=runtime, required_raw_files=required, workers=1)
    with pytest.raises(FileExistsError, match="new run identity"):
        run_cases(run_root=root, source={}, cases=cases, runtime=runtime, required_raw_files=required, workers=1)
    manifest = run_cases(run_root=root, source={}, cases=cases, runtime=runtime, required_raw_files=required, workers=1, replace=True)
    assert manifest["status"] == "completed"


def test_run_cases_validates_names_and_required_files(tmp_path: Path, runtime: Runtime) -> None:
    with pytest.raises(ValueError, match="case must be one simple identifier"):
        run_cases(run_root=tmp_path / "r", source={}, cases={"bad case": {"decks": {"dc_op": "x"}}}, runtime=runtime,
                  required_raw_files={"dc_op": []})
    with pytest.raises(ValueError, match="no required_raw_files"):
        run_cases(run_root=tmp_path / "r", source={}, cases={"c": {"decks": {"hb_diff": "x"}}}, runtime=runtime,
                  required_raw_files={"dc_op": []})
    with pytest.raises(ValueError, match="declares no decks"):
        run_cases(run_root=tmp_path / "r", source={}, cases={"c": {"decks": {}}}, runtime=runtime, required_raw_files={})
