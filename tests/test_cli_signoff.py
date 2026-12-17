"""`codify signoff` and `codify layout` (offline; no Bridge, no Calibre)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from codify_virtuoso.operations import layout as layout_ops
from codify_virtuoso.operations import signoff as ops
from codify_virtuoso.workspace.project import Workspace
from test_workspace_cli import LIBRARY, make_workspace, run_cli


def tool_manifest(root: Path) -> dict[str, object]:
    """A signoff manifest whose tool and layer-map paths exist under a temporary root."""
    (root / "tools/calibre/bin").mkdir(parents=True)
    (root / "tools/calibre/bin/calibre").write_text("")
    (root / "tools/cadence").mkdir()
    (root / "tools/cadence/strmout").write_text("")
    (root / "tools/stream.layermap").write_text("")
    return {
        "run_id": "template",
        "oa": {"library": LIBRARY, "cell": "TOP", "layout_view": "layout", "schematic_view": "schematic"},
        "stream": {"layermap": str(root / "tools/stream.layermap")},
        "tools": {"calibre_home": str(root / "tools/calibre"), "cadence_bin": str(root / "tools/cadence")},
        "stages": {
            "drc": {"enabled": True, "rules": "$DECK/drc.cal", "summary_report": "{cell}.drc.report"},
            "lvs": {"enabled": True, "rules": "$DECK/lvs.cal"},
            "pex": {"enabled": True, "rules": "$DECK/lvs.cal", "techfile": "x"},
        },
    }


def signoff_workspace(tmp_path: Path, filename: str = "signoff_required.json") -> Path:
    root = make_workspace(tmp_path)
    design = root / "designs" / "C1"
    design.mkdir(parents=True)
    (design / filename).write_text(json.dumps(tool_manifest(tmp_path)))
    (root / "cds.lib").write_text("")   # beside oa_root = <root>/oa
    return root


CHECKS = {"drc": {"verdict": "clean", "total_results": 0}, "lvs": {"verdict": "CORRECT"}}


# ---- names -------------------------------------------------------------------------------------


def test_default_layout_keeps_todays_signoff_names(tmp_path: Path) -> None:
    ws = Workspace.at(make_workspace(tmp_path))
    runs = tmp_path / "runs"
    d = tmp_path / "designs" / "C1"
    fields = {"run_root": ws.config.run_root, "workspace_root": ws.root}
    assert ws.text("signoff_run_id", cell="C1") == "C1-signoff-default"
    assert ws.path("signoff_run_dir", cell="C1", run_id="C1-signoff-default", **fields) == runs / "signoff" / "C1-signoff-default"
    assert ws.path("signoff_check_run_dir", cell="C1", layout_view="layout_s1_l1", **fields) == runs / "signoff" / "C1" / "layout_s1_l1"
    assert ws.path("signoff_verdict", cell="C1", layout_view="layout_s1_l1", **fields) == d / "signoff" / "layout_s1_l1.json"
    assert (ws.path("signoff_verdict_earlier", cell="C1", layout_view="L", utc="U", **fields)
            == d / "signoff" / "earlier" / "L-U-failed.json")
    assert ws.path("calibre_view_run_dir", cell="C1", view="calibre_x", **fields) == runs / "pex" / "C1" / "calibre_x"
    assert layout_ops.inventory_dir(ws, "devices_r27") == tmp_path / "vdraw" / "symbols" / "_layout" / "devices_r27"
    assert ops.default_cds_lib(ws) == tmp_path / "cds.lib"


# ---- signoff run -------------------------------------------------------------------------------


def test_signoff_run_plan_names_the_default_run_and_refuses_reuse(tmp_path: Path, capsys) -> None:
    root = signoff_workspace(tmp_path, "signoff.json")
    code, out = run_cli(capsys, "signoff", "run", "C1", "--plan", "--workspace", str(root))
    assert code == 0 and out["status"] == "planned"
    assert out["run_id"] == "C1-signoff-default"
    assert out["run_dir"] == str(tmp_path / "runs" / "signoff" / "C1-signoff-default")
    assert out["enabled_stages"] == ["drc", "lvs", "pex"]
    (tmp_path / "runs" / "signoff" / "R2").mkdir(parents=True)
    code, out = run_cli(capsys, "signoff", "run", "C1", "R2", "--plan", "--workspace", str(root))
    assert code == 1 and "refusing" in out["error"]


def test_signoff_run_keeps_its_evidence_record(tmp_path: Path, monkeypatch, capsys) -> None:
    root = signoff_workspace(tmp_path, "signoff.json")

    class Session:
        client = object()
        evidence = {"profile": "p"}

    monkeypatch.setattr(ops, "connect_verified", lambda config, library_name: Session())
    monkeypatch.setattr(ops, "run_signoff", lambda client, manifest, run_dir, cds_lib: {
        "status": "completed_with_failures", "failed_stages": ["pex"], "cds_lib": str(cds_lib)})
    code, out = run_cli(capsys, "signoff", "run", "C1", "R1", "--workspace", str(root))
    assert code == 1 and out["failed_stages"] == ["pex"]
    record = json.loads((tmp_path / "runs/signoff/R1/manifest.json").read_text())
    assert record["status"] == "completed_with_failures" and record["bridge"] == {"profile": "p"}
    assert record["cds_lib"] == str(tmp_path / "cds.lib")
    assert record["signoff"]["cds_lib"] == str(tmp_path / "cds.lib")


# ---- signoff check -----------------------------------------------------------------------------


def test_check_writes_run_folder_summary_and_design_verdict(tmp_path: Path, monkeypatch, capsys) -> None:
    root = signoff_workspace(tmp_path)
    seen = {}

    def fake_check(manifest, run_dir, cds_lib):
        seen.update(manifest=manifest, run_dir=run_dir)
        return {"context": {}, "stages": {}, "checks": CHECKS}

    monkeypatch.setattr(ops, "run_drc_lvs_check", fake_check)
    argv = ("signoff", "check", "C1", "--layout-view", "layout_a", "--schematic-view", "schematic_b",
            "--workspace", str(root))
    code, out = run_cli(capsys, *argv)
    run_dir = tmp_path / "runs" / "signoff" / "C1" / "layout_a"
    assert code == 0 and out["passed"] and out["run_id"] == "layout_a"
    assert seen["run_dir"] == run_dir
    assert seen["manifest"]["oa"] == {"library": LIBRARY, "cell": "C1", "layout_view": "layout_a",
                                      "schematic_view": "schematic_b"}
    assert seen["manifest"]["stages"]["pex"]["enabled"] is False
    record = json.loads((run_dir / "manifest.json").read_text())
    assert record["kind"] == "drc_lvs_check" and record["status"] == "completed"
    verdict = tmp_path / "designs" / "C1" / "signoff" / "layout_a.json"
    assert verdict.read_bytes() == (run_dir / "summary.json").read_bytes()

    code, out = run_cli(capsys, *argv)          # the fixed folder is replaced only on --replace
    assert code == 1 and "refusing" in out["error"]
    code, out = run_cli(capsys, *argv, "--replace")
    assert code == 0 and out["earlier_verdict"] is None


def test_replacing_a_failed_verdict_keeps_it_under_earlier(tmp_path: Path, monkeypatch, capsys) -> None:
    root = signoff_workspace(tmp_path)
    checks = {"drc": {"verdict": "violations"}, "lvs": {"verdict": "CORRECT"}}
    monkeypatch.setattr(ops, "run_drc_lvs_check", lambda manifest, run_dir, cds_lib: {"checks": checks})
    code, out = run_cli(capsys, "signoff", "check", "C1", "--workspace", str(root))
    assert code == 1 and out["passed"] is False and out["layout_view"] == "layout"
    checks.update(CHECKS)
    code, out = run_cli(capsys, "signoff", "check", "C1", "--replace", "--workspace", str(root))
    assert code == 0 and out["passed"]
    earlier = Path(out["earlier_verdict"])
    assert earlier.parent == tmp_path / "designs" / "C1" / "signoff" / "earlier"
    assert earlier.name.startswith("layout-") and earlier.name.endswith("-failed.json")
    assert json.loads(earlier.read_text())["passed"] is False


def test_replace_refuses_a_folder_that_is_not_an_earlier_check(tmp_path: Path, capsys) -> None:
    root = signoff_workspace(tmp_path)
    (tmp_path / "runs" / "signoff" / "C1" / "layout").mkdir(parents=True)
    code, out = run_cli(capsys, "signoff", "check", "C1", "--replace", "--plan", "--workspace", str(root))
    assert code == 1 and "only replaces an earlier drc_lvs_check" in out["error"]


def test_check_failure_keeps_the_failed_record(tmp_path: Path, monkeypatch, capsys) -> None:
    root = signoff_workspace(tmp_path)

    def boom(manifest, run_dir, cds_lib):
        raise RuntimeError("calibre died")

    monkeypatch.setattr(ops, "run_drc_lvs_check", boom)
    code, out = run_cli(capsys, "signoff", "check", "C1", "--stages", "lvs", "--workspace", str(root))
    assert code == 1 and out["status"] == "failed" and "calibre died" in out["error"]
    record = json.loads((tmp_path / "runs/signoff/C1/layout/manifest.json").read_text())
    assert record["status"] == "failed" and record["stages_requested"] == ["lvs"]
    assert not (tmp_path / "designs/C1/signoff/layout.json").exists()


# ---- calibre-view ------------------------------------------------------------------------------


def test_calibre_view_plan_and_run(tmp_path: Path, monkeypatch, capsys) -> None:
    root = make_workspace(tmp_path)
    netlist = tmp_path / "C1.pex.netlist"
    cellmap = tmp_path / "calibre.cellmap"
    netlist.write_text("")
    cellmap.write_text("")
    argv = ("signoff", "calibre-view", "C1", "--netlist", str(netlist), "--cellmap", str(cellmap),
            "--view", "calibre_s1", "--workspace", str(root))
    code, out = run_cli(capsys, *argv, "--plan")
    run_dir = tmp_path / "runs" / "pex" / "C1" / "calibre_s1"
    assert code == 0 and out["run_dir"] == str(run_dir) and out["library"] == LIBRARY

    class Session:
        client = object()
        evidence = {}

    monkeypatch.setattr(ops, "connect_verified", lambda config, library_name: Session())
    monkeypatch.setattr(ops, "generate_calibre_view", lambda client, **kw: {
        "status": "completed", "summary": {"run_dir": str(kw["run_dir"]), "open": kw["settings"]["open_calibreview"]}})
    code, out = run_cli(capsys, *argv)
    assert code == 0 and out["view"] == f"{LIBRARY}/C1/calibre_s1"
    assert out["summary"] == {"run_dir": str(run_dir), "open": "don't_open"}
    assert json.loads((run_dir / "manifest.json").read_text())["arguments"]["view"] == "calibre_s1"
    code, out = run_cli(capsys, *argv)
    assert code == 1 and "refusing" in out["error"]


def test_calibre_view_can_skip_check_and_save(tmp_path: Path, monkeypatch, capsys) -> None:
    root = make_workspace(tmp_path)
    netlist = tmp_path / "C1.pex.netlist"
    cellmap = tmp_path / "calibre.cellmap"
    netlist.write_text("")
    cellmap.write_text("")
    seen = {}

    class Session:
        client = object()
        evidence = {}

    monkeypatch.setattr(ops, "connect_verified", lambda config, library_name: Session())
    monkeypatch.setattr(ops, "generate_calibre_view", lambda client, **kw: seen.update(kw) or {"status": "completed", "summary": {}})
    base = ("signoff", "calibre-view", "C1", "--netlist", str(netlist), "--cellmap", str(cellmap), "--workspace", str(root))
    code, _ = run_cli(capsys, *base, "--view", "calibre_a")
    assert code == 0 and seen["check_and_save"] is True
    code, _ = run_cli(capsys, *base, "--view", "calibre_b", "--no-check-and-save")
    assert code == 0 and seen["check_and_save"] is False


def test_generate_calibre_view_skips_check_and_save_when_asked(tmp_path: Path, monkeypatch) -> None:
    from codify_virtuoso.cadence import calibre_view as cv
    netlist = tmp_path / "n.sp"; cellmap = tmp_path / "m.cellmap"
    netlist.write_text(""); cellmap.write_text("")
    exists = iter(["nil", "t"])
    monkeypatch.setattr(cv, "ensure_calibre_skill", lambda client: True)
    monkeypatch.setattr(cv, "_run", lambda client, skill, context, timeout=60: next(exists) if context == "view lookup" else "")
    monkeypatch.setattr(cv, "parse_log_summary", lambda text: {"completed": True, "errors": 0})
    monkeypatch.setattr(cv, "check_and_save_cellview", lambda *a: (_ for _ in ()).throw(AssertionError("must not run")))
    monkeypatch.setattr(cv, "read_cellview_properties", lambda *a: {"CALVIEW": "TRUE"})
    record = cv.generate_calibre_view(object(), netlist=netlist, library="lib", cell="C", view="calibre",
                                      cellmap=cellmap, run_dir=tmp_path, check_and_save=False)
    assert record["status"] == "completed" and record["check_and_save"]["skipped"] is True


# ---- layout inventory --------------------------------------------------------------------------


def test_layout_inventory_plan_uses_the_named_set(tmp_path: Path, capsys) -> None:
    root = make_workspace(tmp_path)
    base = ("layout", "inventory", "--scratch-library", "scratch_lib", "--scratch-cell", "probe",
            "--workspace", str(root), "--plan")
    code, out = run_cli(capsys, *base[:2], "devA", "silres", *base[2:], "--set", "devices_x")
    target = tmp_path / "vdraw" / "symbols" / "_layout" / "devices_x"
    assert code == 0 and out["output_dir"] == str(target) and out["cells"] == ["devA", "silres"]
    assert out["library"] == "tech" and out["technology"] == "tech"

    target.mkdir(parents=True)
    (target / "devA.json").write_text("{}")
    code, out = run_cli(capsys, *base[:2], "devA", *base[2:], "--set", "devices_x")
    assert code == 1 and "refusing" in out["error"]
    code, out = run_cli(capsys, *base, "--set", "devices_y")
    assert code == 1 and "exactly one" in out["error"]


def test_layout_inventory_captures_each_device(tmp_path: Path, monkeypatch, capsys) -> None:
    root = make_workspace(tmp_path)

    class Session:
        client = object()
        evidence = {"profile": "p"}

    monkeypatch.setattr(Workspace, "session", lambda self: Session())
    monkeypatch.setattr(layout_ops, "read_preflight", lambda client, **kw: {"layout_cells": ["a", "b"]})
    monkeypatch.setattr(layout_ops, "require_preflight", lambda facts, expected_technology: None)

    def capture(client, *, cell, **kw):
        if cell == "b":
            raise RuntimeError("no pcell")
        return {"status": "evaluated", "evaluations": [{"name": "pcell_default", "status": "evaluated"}]}

    monkeypatch.setattr(layout_ops, "capture_device", capture)
    out_dir = tmp_path / "inv"
    code, out = run_cli(capsys, "layout", "inventory", "--all-layout-cells", "--scratch-library", "s",
                        "--scratch-cell", "probe", "--output-dir", str(out_dir), "--workspace", str(root))
    assert code == 1 and out["failed_cells"] == ["b"] and out["counts"] == {"evaluated": 1, "failed": 1}
    index = json.loads((out_dir / "layout-index.json").read_text())
    assert index["status"] == "completed" and index["selection"] == "all_layout_cells"
    assert index["bridge"] == {"profile": "p"}
    assert json.loads((out_dir / "b.json").read_text())["error"] == "RuntimeError: no pcell"


def test_catalog_lists_the_signoff_and_layout_commands(capsys) -> None:
    code, out = run_cli(capsys, "commands", "--json")
    names = {item["command"] for item in out["commands"]}
    assert {"signoff run", "signoff check", "signoff calibre-view", "layout inventory"} <= names
