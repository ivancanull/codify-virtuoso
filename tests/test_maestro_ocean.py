from __future__ import annotations

from pathlib import Path

from codify_virtuoso.cadence.maestro_ocean import render_ocean


def test_renders_explicit_deck_variables_analysis_and_results_directory(tmp_path: Path) -> None:
    text = render_ocean(
        manifest={"variables": {"VBIAS": "0.9", "TEMP": "25"}},
        test={"analysis": {"name": "ac", "options": {"start": "1G", "stop": "200G", "dec": "100"}}, "variables": {"ACIN": "1"}},
        deck=Path("/runs/l3/ac/input.scs"),
        results_dir=Path("/runs/ocean/ac/psf"),
    )
    assert "simulator('spectre)" in text
    assert 'design("/runs/l3/ac/input.scs")' in text
    assert 'resultsDir("/runs/ocean/ac/psf")' in text
    assert 'desVar("ACIN" "1")' in text
    assert 'desVar("VBIAS" "0.9")' in text
    assert 'temp("25")' in text
    assert "analysis('ac ?start \"1G\" ?stop \"200G\" ?dec 100)" in text
    assert "incrType" not in text
    assert "?sweep" not in text
    assert text.rstrip().endswith("exit()")
