"""Offline tests for manifest-declared PVT corners in a saved Maestro setup."""

from __future__ import annotations

import stat
from pathlib import Path
from types import SimpleNamespace

import pytest

from codify_virtuoso.cadence.maestro_common import corner_setup_skill, read_saved_corners
from codify_virtuoso.cadence.maestro_design_point import convert_history_psf
from codify_virtuoso.cadence.maestro_multi_analysis import corner_differences, validate_corners
from codify_virtuoso.cadence.maestro_readback import _execution_contract
from codify_virtuoso.cadence.maestro_runner import (
    read_history_point_statuses,
    read_history_test_statuses,
    read_point_conditions,
)

LIB = "models/corners.scs"
DESIGN = "models/main.scs"
SLOW = {"name": "slow", "temperatures": ["0", "27", "125"],
        "models": [{"file": DESIGN, "section": ""}, {"file": LIB, "section": "ss"}]}


def test_validate_corners_accepts_a_declared_corner_and_rejects_bad_ones() -> None:
    validate_corners({"corners": [SLOW]})
    validate_corners({})
    for bad in (
        {**SLOW, "name": "Nominal"},
        {**SLOW, "temperatures": ["hot"]},
        {**SLOW, "temperatures": ["27", "27"]},
        {**SLOW, "models": []},
        {**SLOW, "models": [{"file": "", "section": ""}]},
        {**SLOW, "models": [SLOW["models"][0], SLOW["models"][0]]},
        {"name": "slow", "temperatures": ["27"]},
    ):
        with pytest.raises(ValueError):
            validate_corners({"corners": [bad]})
    with pytest.raises(ValueError, match="unique"):
        validate_corners({"corners": [SLOW, SLOW]})


def test_corner_setup_skill_sets_temperatures_section_and_enables() -> None:
    skill = corner_setup_skill(SLOW, session="fnxSession5")
    assert 'when(axlGetCorner(sdb "slow") maeDeleteCorner("slow" ?session "fnxSession5"))' in skill
    assert skill.index("maeDeleteCorner") < skill.index("maeSetCorner")
    assert 'maeSetCorner("slow" ?session "fnxSession5")' in skill
    # main.scs is included first and without a section; the library follows with its section
    assert skill.index('axlPutModel(corn "main.scs")') < skill.index('axlPutModel(corn "corners.scs")')
    assert skill.count("axlSetModelSection") == 1
    assert 'maeSetVar("temperature" "0 27 125" ?typeName "corner"' in skill
    assert 'axlPutModel(corn "corners.scs")' in skill
    assert 'axlSetModelSection(model "ss")' in skill
    assert "axlSetEnabled(corn t)" in skill


class _CornerClient:
    def execute_skill(self, skill: str, *, timeout: int) -> SimpleNamespace:
        if skill.startswith("maeGetSetup"):
            return SimpleNamespace(output='("Nominal" "slow")', errors=[])
        if "axlGetEnabled" in skill:
            return SimpleNamespace(output='"t"', errors=[])
        if "axlGetVars" in skill:
            return SimpleNamespace(output='(("temperature" "0 27 125"))', errors=[])
        if "axlGetModels" in skill:
            return SimpleNamespace(output='(("{}" "") ("{}" "ss"))'.format(DESIGN, LIB), errors=[])
        raise AssertionError(skill)


def test_read_saved_corners_and_compare_with_the_declaration() -> None:
    saved = read_saved_corners(_CornerClient(), "fnxSession5")
    assert saved["Nominal"] == {"builtin": True}
    assert saved["slow"] == {"enabled": True, "temperatures": ["0", "27", "125"], "variables": {}, "models": SLOW["models"]}
    assert corner_differences([SLOW], saved) == []
    assert corner_differences([{**SLOW, "temperatures": ["0", "125"]}], saved) == [
        "corner slow temperatures ['0', '27', '125'] != ['0', '125']"]
    assert corner_differences([], saved) == ["saved corners not declared: ['slow']"]
    reordered = {**SLOW, "models": SLOW["models"][::-1]}
    assert "models" in corner_differences([reordered], saved)[0]


def _setup(corners: list[str]) -> dict:
    return {"maestro": {"library": "lib", "cell": "TB", "view": "maestro"}, "corners": corners,
            "tests": [{"name": "dc", "source_design": {"library": "lib", "cell": "TB"}, "simulator": "spectre",
                       "enabled_analyses": [{"name": "dc", "options": {}}], "variables": {"VDD": "3.3"},
                       "simulator_options": {"temp": "27"}, "outputs": []}]}


def test_export_contract_keeps_the_nominal_corner_beside_pvt_corners() -> None:
    assert _execution_contract(_setup(["Nominal"]))[0]["maestro"]["corner"] == "Nominal"
    assert _execution_contract(_setup(["Nominal", "slow", "fast"]))[0]["maestro"]["corner"] == "Nominal"
    contract, reasons = _execution_contract(_setup(["slow", "fast"]))
    assert contract is None and "Nominal corner beside PVT corners" in reasons[0]


def _history(tmp_path: Path) -> Path:
    root = tmp_path / "Interactive.4"
    for point, temp, section, status in (("1", "27", "tt", "PASS"), ("2", "125", "ss", "FAIL")):
        for test in ("dc", "sp"):
            (root / point / test / "psf").mkdir(parents=True)
            (root / point / test / "psf" / "logStatus").write_text("t\t{}\t{}\n".format(test, status if test == "sp" else "PASS"))
            (root / point / test / "psf" / "dc.dc").write_text("PSF " + point)
            (root / point / test / "netlist").mkdir()
            (root / point / test / "netlist" / "input.scs").write_text(
                'include "{}" section={}\nsimOptions options temp={} tnom=27\n'.format(LIB, section, temp))
    return root


def test_points_are_read_with_their_statuses_and_conditions(tmp_path: Path) -> None:
    root = _history(tmp_path)
    points = read_history_point_statuses(str(root / "psf" / "dc"), "Interactive.4")
    assert list(points) == ["1", "2"]
    assert points["2"]["sp"]["status"] == "failed" and points["1"]["sp"]["status"] == "passed"
    with pytest.raises(RuntimeError, match="2 points"):
        read_history_test_statuses(str(root / "x"), "Interactive.4")
    (root / "3" / "dc" / "netlist").mkdir(parents=True)   # a point that failed before simulating
    points = read_history_point_statuses(str(root / "x"), "Interactive.4")
    assert points["3"]["dc"]["status"] == "missing"
    conditions = read_point_conditions(str(root / "x"), "Interactive.4", "2", "dc")
    assert conditions["temperature"] == "125"
    assert conditions["model_sections"] == [{"file": LIB, "section": "ss"}]


def test_multi_point_psf_copy_is_indexed_by_point(tmp_path: Path) -> None:
    root = _history(tmp_path)
    psf = tmp_path / "psf_tool"
    psf.write_text('#!/bin/sh\ncase "$2" in *logStatus) exit 1;; esac\ncp "$2" "$4"\n')
    psf.chmod(psf.stat().st_mode | stat.S_IEXEC)
    out = convert_history_psf(str(root / "x"), "Interactive.4", ["dc", "sp"], tmp_path / "ascii", psf)
    assert set(out["points"]) == {"1", "2"} and "tests" not in out
    assert (tmp_path / "ascii" / "2" / "sp" / "psf" / "dc.dc").read_text() == "PSF 2"
