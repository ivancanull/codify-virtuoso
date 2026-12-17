"""Offline contract tests for in-Virtuoso Calibre View generation."""

from __future__ import annotations

from pathlib import Path

import pytest

from codify_virtuoso.cadence.calibre_view import (
    DEFAULT_SETTINGS,
    load_calibre_skill_skill,
    load_setup_skill,
    parse_log_summary,
    run_pex_skill,
    setup_text,
)

NETLIST = Path("/runs/CELL.pex.netlist")
CELLMAP = Path("/pdk/calview/1PDKLIB_calibre.cellmap")
LOG = Path("/runs/calview.log")


def entries(text: str) -> dict[str, str]:
    return dict(line.split(" : ", 1) for line in text.splitlines())


def test_the_setup_file_uses_the_format_virtuoso_writes() -> None:
    text = setup_text(netlist=NETLIST, library="lib", cell="CELL", view="calibre",
                      cellmap=CELLMAP, log_path=LOG)
    written = entries(text)
    assert list(written)[:7] == [
        "calibre_view_netlist_file", "output_library", "schematic_library", "cell_name",
        "cellmap_file", "calibreview_log_file", "calibreview_name"]
    assert written["calibre_view_netlist_file"] == str(NETLIST)
    assert (written["output_library"], written["schematic_library"]) == ("lib", "lib")
    assert written["calibreview_name"] == "calibre"
    assert {key: written[key] for key in DEFAULT_SETTINGS} == DEFAULT_SETTINGS


def test_the_open_mode_is_the_callers_and_is_validated() -> None:
    text = setup_text(netlist=NETLIST, library="lib", cell="CELL", view="calibre",
                      cellmap=CELLMAP, log_path=LOG, settings={"open_calibreview": "edit_mode"})
    assert entries(text)["open_calibreview"] == "edit_mode"
    with pytest.raises(ValueError, match="open_calibreview"):
        setup_text(netlist=NETLIST, library="lib", cell="CELL", view="calibre",
                   cellmap=CELLMAP, log_path=LOG, settings={"open_calibreview": "open"})


def test_an_unknown_setting_is_refused_rather_than_written() -> None:
    with pytest.raises(ValueError, match="unknown Calibre View settings"):
        setup_text(netlist=NETLIST, library="lib", cell="CELL", view="calibre",
                   cellmap=CELLMAP, log_path=LOG, settings={"calibreview_nmae": "x"})


def test_paths_handed_to_virtuoso_must_be_absolute_and_quote_free() -> None:
    with pytest.raises(ValueError, match="absolute"):
        run_pex_skill(Path("CELL.pex.netlist"))
    with pytest.raises(ValueError, match="cannot be passed"):
        load_setup_skill(Path('/runs/a"b.setup'))
    assert run_pex_skill(NETLIST) == f'mgc_rve_run_pex("{NETLIST}")'


def test_calibre_skill_loads_from_the_install_virtuoso_sees() -> None:
    skill = load_calibre_skill_skill()
    assert 'getShellEnvVar("MGC_HOME")' in skill
    assert "calibre.OA.skl" in skill


def test_the_log_summary_gives_warnings_and_errors() -> None:
    log = "INFO: Back annotation is completed.\nCalibre View generation completed with 3 WARNINGs and 0 ERRORs.\n"
    assert parse_log_summary(log) == {"completed": True, "warnings": 3, "errors": 0}
    assert parse_log_summary("RUNNING PEX back-annotation...\n") == {"completed": False}
