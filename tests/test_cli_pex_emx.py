"""`codify pex run`, `codify emx gds`, `codify emx run` (offline; no Bridge, Calibre, strmout or EMX)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from codify_virtuoso.cadence import emx_run
from codify_virtuoso.operations import emx as emx_ops
from codify_virtuoso.operations import pex as pex_ops
from test_cli_signoff import tool_manifest
from test_workspace_cli import LIBRARY, make_workspace, run_cli


def pex_workspace(tmp_path: Path, *, cellmap: bool = True) -> Path:
    tables = ""
    if cellmap:
        (tmp_path / "pdk.cellmap").write_text("")
        tables += f'[signoff]\ncalibre_cellmap = "{tmp_path}/pdk.cellmap"\n'
    for name in ("emx", "strmout", "tech.layermap", "tech.objectmap", "proc/p.proc"):
        (tmp_path / "pdk" / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "pdk" / name).write_text("")
    tables += (f'[emx]\nhome = "{tmp_path}/pdk"\nprocess_path = "{tmp_path}/pdk/proc"\nprocess_name = "p.proc"\n'
               f'strmout = "{tmp_path}/pdk/strmout"\nlayermap = "{tmp_path}/pdk/tech.layermap"\n'
               f'objectmap = "{tmp_path}/pdk/tech.objectmap"\n')
    root = make_workspace(tmp_path, layout=tables)
    design = root / "designs" / "C1"
    design.mkdir(parents=True)
    spec = tool_manifest(tmp_path)
    spec["stages"]["pex"]["netlist_format"] = "CALIBREVIEW"
    (design / "pex_required.json").write_text(json.dumps(spec))
    (root / "cds.lib").write_text("")
    return root


PEX = ("pex", "run", "C1", "--layout-view", "layout_v2", "--schematic-view", "schematic_s1")


def test_pex_plan_names_the_fixed_folders_and_the_calibre_view(tmp_path: Path, capsys) -> None:
    root = pex_workspace(tmp_path)
    code, out = run_cli(capsys, *PEX, "--plan", "--workspace", str(root))
    assert code == 0 and out["status"] == "planned"
    assert out["calibre_view"] == "calibre_v2"
    assert out["pex_run_dir"] == str(tmp_path / "runs/pex/C1/layout_v2")
    assert out["view_run_dir"] == str(tmp_path / "runs/pex/C1/calibre_v2")
    assert out["record"] == str(root / "designs/C1/pex/calibre_v2.json")
    assert out["pex_netlist"].endswith("layout_v2/C1.pex.netlist") and out["supersedes"] == []
    assert not (tmp_path / "runs").exists()


def test_effective_spec_turns_drc_off_and_sets_the_identity(tmp_path: Path) -> None:
    template = tool_manifest(tmp_path)
    template["stages"]["pex"]["netlist_format"] = "CALIBREVIEW"
    spec = pex_ops.effective_spec(template, library="L", cell="C1", layout_view="lv", schematic_view="sv")
    assert spec["oa"] == {"library": "L", "cell": "C1", "layout_view": "lv", "schematic_view": "sv"}
    assert spec["stages"]["drc"]["enabled"] is False and spec["run_id"] == "C1-lv-pex"
    template["stages"]["pex"]["netlist_format"] = "SPICE"
    with pytest.raises(ValueError, match="CALIBREVIEW"):
        pex_ops.effective_spec(template, library="L", cell="C1", layout_view="lv", schematic_view="sv")


def test_pex_refuses_earlier_evidence_without_replace_and_needs_a_cellmap(tmp_path: Path, capsys) -> None:
    root = pex_workspace(tmp_path)
    (tmp_path / "runs/pex/C1/layout_v2").mkdir(parents=True)
    code, out = run_cli(capsys, *PEX, "--plan", "--workspace", str(root))
    assert code == 1 and "--replace" in out["error"]
    code, out = run_cli(capsys, *PEX, "--plan", "--replace", "--workspace", str(root))
    assert code == 0 and out["supersedes"] == [str(tmp_path / "runs/pex/C1/layout_v2")]

    bare = pex_workspace(tmp_path / "b", cellmap=False)
    code, out = run_cli(capsys, *PEX, "--plan", "--workspace", str(bare))
    assert code == 1 and "calibre_cellmap" in out["error"]


def test_supersede_keeps_earlier_folders_and_records(tmp_path: Path) -> None:
    run_dir, record = tmp_path / "layout_v", tmp_path / "calibre_v.json"
    run_dir.mkdir()
    record.write_text("{}")
    moved = pex_ops._supersede([run_dir, record, tmp_path / "absent"])
    assert len(moved) == 2 and not run_dir.exists() and not record.exists()
    assert all(Path(p).exists() and "-superseded-" in p for p in moved.values())
    assert moved[str(record)].endswith(".json")


def test_emx_gds_plan_is_pin_aware(tmp_path: Path, capsys) -> None:
    root = pex_workspace(tmp_path)
    code, out = run_cli(capsys, "emx", "gds", "C1", "--view", "layout_s1_l1_cut", "--plan", "--workspace", str(root))
    assert code == 0 and out["run_dir"].startswith(str(tmp_path / "runs/emx/C1/layout_s1_l1_cut-gds-"))
    command = out["command"]
    assert command[command.index("-pinAttNum") + 1] == "1" and command[command.index("-objectMap") + 1].endswith("tech.objectmap")
    assert command[command.index("-library") + 1] == LIBRARY and out["gds"].endswith("/C1.gds")


def test_emx_gds_needs_the_stream_fields(tmp_path: Path, capsys) -> None:
    root = make_workspace(tmp_path)
    code, out = run_cli(capsys, "emx", "gds", "C1", "--view", "layout", "--plan", "--workspace", str(root))
    assert code == 1 and "strmout, layermap, objectmap" in out["error"]


def emx_input(tmp_path: Path) -> Path:
    gds = tmp_path / "in" / "C1.gds"
    gds.parent.mkdir()
    gds.write_bytes(b"GDS")
    for name in ("emx", "p.proc", "cshrc"):
        (tmp_path / name).write_text("")
    spec = {"schema": "codify-emx-run/1", "executable": str(tmp_path / "emx"), "process_file": str(tmp_path / "p.proc"),
            "cadence_cshrc": str(tmp_path / "cshrc"), "gds_file": str(gds),
            "gds_sha256": hashlib.sha256(b"GDS").hexdigest(), "gds_cell": "C1", "raw_run": str(tmp_path / "raw"),
            "ports": [{"id": "P000", "pin": "A", "reference": False}, {"id": "G000", "pin": "GND", "reference": True}],
            "sweep_Hz": {"start": 1e9, "stop": 3e11, "step": 1e9}, "solver_options": ["-e", "1"]}
    path = tmp_path / "in" / "emx_input.json"
    path.write_text(json.dumps(spec))
    return path


def test_emx_run_plan_checks_the_gds_hash(tmp_path: Path, capsys) -> None:
    path = emx_input(tmp_path)
    code, out = run_cli(capsys, "emx", "run", str(path), "--plan")
    assert code == 0 and out["ports"] == 2 and "-x" in out["command"] and out["replaces"] is None
    (tmp_path / "in" / "C1.gds").write_bytes(b"changed")
    code, out = run_cli(capsys, "emx", "run", str(path), "--plan")
    assert code == 1 and "hash differs" in out["error"]


def test_emx_run_keeps_an_earlier_raw_run(tmp_path: Path, capsys, monkeypatch) -> None:
    path = emx_input(tmp_path)
    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "manifest.json").write_text(json.dumps({"status": "completed"}))
    code, out = run_cli(capsys, "emx", "run", str(path))
    assert code == 1 and "--replace" in out["error"]

    def fake(input_path):
        Path(raw).mkdir()
        return {"status": "completed", "outputs": [str(raw / "network.s3p")], "returncode": 0}
    monkeypatch.setattr(emx_ops, "execute_emx", fake)
    code, out = run_cli(capsys, "emx", "run", str(path), "--replace")
    assert code == 0 and "-superseded-" in out["earlier_run"] and Path(out["earlier_run"], "manifest.json").is_file()


def test_run_emx_script_still_prints_one_status_line(tmp_path: Path, capsys, monkeypatch) -> None:
    monkeypatch.setattr(emx_run, "execute_emx", lambda p: {"status": "failed", "input": {"raw_run": "/r"}})
    assert emx_run.run_emx(tmp_path / "x.json") == 1
    assert json.loads(capsys.readouterr().out) == {"status": "failed", "manifest": "/r/manifest.json"}
