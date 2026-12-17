"""Offline tests for the batch DRC/LVS check manifest and CDL setup."""

from __future__ import annotations

from pathlib import Path

import pytest

from codify_virtuoso.cadence.signoff import cdl_si_env, check_manifest, check_passed


def tool_tree(root: Path) -> dict[str, object]:
    """A manifest whose tool and layer-map paths exist under a temporary root."""
    (root / "calibre/bin").mkdir(parents=True)
    (root / "calibre/bin/calibre").write_text("")
    (root / "cadence").mkdir()
    (root / "cadence/strmout").write_text("")
    (root / "stream.layermap").write_text("")
    return {
        "run_id": "template",
        "oa": {"library": "lib", "cell": "TOP", "layout_view": "layout", "schematic_view": "schematic"},
        "stream": {"layermap": str(root / "stream.layermap")},
        "tools": {"calibre_home": str(root / "calibre"), "cadence_bin": str(root / "cadence")},
        "stages": {
            "drc": {"enabled": True, "rules": "$DECK/drc.cal", "summary_report": "{cell}.drc.report"},
            "lvs": {"enabled": True, "rules": "$DECK/lvs.cal"},
            "pex": {"enabled": True, "rules": "$DECK/lvs.cal", "techfile": "x"},
        },
    }


def test_the_check_enables_only_the_requested_stages_and_never_extraction(tmp_path: Path) -> None:
    manifest = check_manifest(tool_tree(tmp_path), run_id="INV-check-a", stages=["drc"],
                              oa_overrides={"cell": "INV"})
    assert manifest["run_id"] == "INV-check-a"
    assert manifest["oa"]["cell"] == "INV"
    assert manifest["oa"]["library"] == "lib"
    enabled = {name: stage["enabled"] for name, stage in manifest["stages"].items()}
    assert enabled == {"drc": True, "lvs": False, "pex": False}


def test_the_input_manifest_is_not_changed(tmp_path: Path) -> None:
    source = tool_tree(tmp_path)
    check_manifest(source, run_id="r", stages=["lvs"], oa_overrides={"cell": "INV"})
    assert source["oa"]["cell"] == "TOP"
    assert source["stages"]["pex"]["enabled"] is True


def test_a_drc_check_requires_a_declared_summary_report(tmp_path: Path) -> None:
    source = tool_tree(tmp_path)
    del source["stages"]["drc"]["summary_report"]
    with pytest.raises(ValueError, match="summary_report"):
        check_manifest(source, run_id="r", stages=["drc"], oa_overrides={})


def test_unknown_or_undeclared_stages_are_refused(tmp_path: Path) -> None:
    source = tool_tree(tmp_path)
    with pytest.raises(ValueError, match="check stages"):
        check_manifest(source, run_id="r", stages=["pex"], oa_overrides={})
    del source["stages"]["lvs"]
    with pytest.raises(ValueError, match="no lvs stage"):
        check_manifest(source, run_id="r", stages=["lvs"], oa_overrides={})


def test_an_invalid_cell_override_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        check_manifest(tool_tree(tmp_path), run_id="r", stages=["drc"],
                       oa_overrides={"cell": "../other"})


def test_the_batch_si_env_names_the_schematic_and_view_lists() -> None:
    text = cdl_si_env("lib", "INV", "schematic", ["auCdl", "schematic"], ["auCdl"])
    assert 'simCellName = "INV"' in text
    assert 'simViewName = "schematic"' in text
    assert 'simSimulator = "auCdl"' in text
    assert "simViewList = '(\"auCdl\" \"schematic\")" in text
    assert "simStopList = '(\"auCdl\")" in text


def test_a_check_passes_only_when_every_requested_stage_passes() -> None:
    assert check_passed({"drc": {"verdict": "clean"}, "lvs": {"verdict": "CORRECT"}})
    assert check_passed({"drc": {"verdict": "clean"}})
    assert not check_passed({"drc": {"verdict": "clean"}, "lvs": {"verdict": "INCORRECT"}})
    assert not check_passed({"drc": {"verdict": "violations"}})
    assert not check_passed({"lvs": {"verdict": "error"}})
    assert not check_passed({})
