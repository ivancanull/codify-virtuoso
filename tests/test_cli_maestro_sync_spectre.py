"""codify maestro sync-corners / sync-switch-view-list / validate, spectre campaign, emx load, oa copy (offline)."""

from __future__ import annotations

import json
from pathlib import Path
import re
from types import SimpleNamespace

import pytest

from codify_virtuoso import cli
from codify_virtuoso.operations import OperationFailed
from codify_virtuoso.operations import emx as emx_ops
from codify_virtuoso.operations import maestro as ops
from codify_virtuoso.operations import oa as oa_ops
from codify_virtuoso.operations import spectre as spectre_ops
from codify_virtuoso.workspace.project import Workspace

from test_workspace_cli import LIBRARY, make_workspace, run_cli


def _manifest(monkeypatch, root: Path, *, cell: str = "TB_X", view: str = "maestro", filename: str = "maestro_manifest.json",
              **extra) -> Path:
    design = root / "designs" / cell
    design.mkdir(parents=True, exist_ok=True)
    path = design / filename
    path.write_text("{}\n")
    manifest = {"oa": {"library": LIBRARY, "cell": cell, "view": "schematic"},
                "maestro": {"library": LIBRARY, "cell": cell, "view": view},
                "tests": [{"name": "sp"}], **extra}
    monkeypatch.setattr(ops, "load_manifest", lambda _path: manifest)
    return path


# ---- catalog -----------------------------------------------------------------------------------


def test_catalog_lists_the_new_commands(capsys) -> None:
    code, out = run_cli(capsys, "commands", "--json")
    commands = {item["command"]: {arg["name"] for arg in item["arguments"]} for item in out["commands"]}
    assert commands["maestro sync-corners"] == {"cell", "manifest", "plan"}
    assert commands["maestro sync-switch-view-list"] == {"cell", "manifest", "plan"}
    assert commands["maestro validate"] == {"cell", "manifest"}
    assert commands["spectre campaign"] == {"cell", "run_id", "manifest", "coordinates", "plan"}
    assert commands["emx load"] == {"plan"}
    assert commands["oa copy"] == {"source_library", "copy", "output", "plan"}


# ---- maestro sync-corners ----------------------------------------------------------------------


def test_sync_corners_plan_shares_one_utc_and_keeps_todays_run_ids(tmp_path: Path, monkeypatch, capsys) -> None:
    root = make_workspace(tmp_path)
    _manifest(monkeypatch, root, corners={"fast_0C": {"temperature": [0]}})
    code, out = run_cli(capsys, "maestro", "sync-corners", "TB_X", "--plan", "--workspace", str(root))
    assert code == 0 and out["status"] == "planned" and out["corners"] == {"fast_0C": {"temperature": [0]}}
    utc = out["run_id"].removeprefix("maestro-TB_X-corners-")
    assert re.fullmatch(r"\d{8}T\d{6}Z", utc)
    assert out["pre_run_id"] == f"maestro-TB_X-pre-corners-{utc}"
    assert out["post_run_id"] == f"maestro-TB_X-post-corners-{utc}"
    assert out["steps"] == ["l2_readback_before", "sync_corners", "l2_readback_after"]


def test_sync_corners_refuses_no_corners_and_another_cell(tmp_path: Path, monkeypatch, capsys) -> None:
    root = make_workspace(tmp_path)
    _manifest(monkeypatch, root)
    code, out = run_cli(capsys, "maestro", "sync-corners", "TB_X", "--plan", "--workspace", str(root))
    assert code == 1 and "no corners" in out["error"]

    _manifest(monkeypatch, root, cell="TB_X", corners={"c": {}})
    (root / "designs" / "TB_Y").mkdir()
    (root / "designs" / "TB_Y" / "maestro_manifest.json").write_text("{}\n")
    code, out = run_cli(capsys, "maestro", "sync-corners", "TB_Y", "--plan", "--workspace", str(root))
    assert code == 1 and "must be 'TB_Y'" in out["error"]


def test_sync_corners_chain_reads_back_around_the_sync(tmp_path: Path, monkeypatch) -> None:
    ws = Workspace.at(make_workspace(tmp_path))
    manifest = _manifest(monkeypatch, tmp_path, view="maestro_r1", filename="maestro_r1_manifest.json", corners={"c": {}})
    calls = []

    def fake_read(config, **kw):
        calls.append(("read", kw["run_id"], kw["view"], kw["source_manifest"]))
        return {"status": "l2_maestro_readback_complete", "run_id": kw["run_id"]}

    def fake_sync(config, path, *, run_id):
        calls.append(("sync", run_id, path))
        return {"status": "l2_maestro_corners_synchronized", "run_id": run_id}

    monkeypatch.setattr(ops, "read_saved_setup", fake_read)
    monkeypatch.setattr(ops, "sync_saved_corners_manifest", fake_sync)
    result = ops.sync_corners(ws, "TB_X", "maestro_r1_manifest.json")
    assert result["status"] == "l2_maestro_corners_synchronized"
    assert [c[0] for c in calls] == ["read", "sync", "read"]
    assert calls[0][1].startswith("maestro-TB_X-maestro_r1-pre-corners-") and calls[0][2:] == ("maestro_r1", manifest)
    assert calls[1][1].startswith("maestro-TB_X-maestro_r1-corners-") and calls[1][2] == manifest

    def failing_sync(config, path, *, run_id):
        raise OperationFailed({"status": "failed", "stage": "sync_corners", "error": "no view"})

    monkeypatch.setattr(ops, "sync_saved_corners_manifest", failing_sync)
    with pytest.raises(OperationFailed) as failure:
        ops.sync_corners(ws, "TB_X", "maestro_r1_manifest.json")
    assert failure.value.summary["stage"] == "sync_corners" and "l2_readback_before" in failure.value.summary["steps"]


def test_sync_record_keeps_the_script_evidence_and_failure(tmp_path: Path, monkeypatch) -> None:
    ws = Workspace.at(make_workspace(tmp_path))
    manifest = _manifest(monkeypatch, tmp_path, corners={"c": {"temperature": [27]}})
    run_dir = tmp_path / "runs" / "R1"
    run_dir.mkdir(parents=True)
    monkeypatch.setattr(ops, "initialize_run", lambda config, run_id: SimpleNamespace(run_dir=run_dir, run_id=run_id))
    monkeypatch.setattr(ops, "connect_verified", lambda config, library_name: SimpleNamespace(client="C", evidence={"probe": 3}))
    monkeypatch.setattr(ops, "maestro_view_exists", lambda *a, **k: True)
    monkeypatch.setattr(ops, "sync_saved_corners", lambda client, m: {"c": {"temperature": "27"}})

    result = ops.sync_saved_corners_manifest(ws.config, manifest, run_id="R1")
    record = json.loads((run_dir / "manifest.json").read_text())
    assert result["status"] == record["status"] == "l2_maestro_corners_synchronized"
    assert record["corners"] == {"c": {"temperature": [27]}} and record["applied"] == {"c": {"temperature": "27"}}
    assert record["stage"] == "complete" and (run_dir / "inputs" / "maestro_manifest.json").is_file()

    (run_dir / "inputs" / "maestro_manifest.json").unlink()
    (run_dir / "inputs").rmdir()
    monkeypatch.setattr(ops, "maestro_view_exists", lambda *a, **k: False)
    with pytest.raises(OperationFailed) as failure:
        ops.sync_saved_corners_manifest(ws.config, manifest, run_id="R1")
    record = json.loads((run_dir / "manifest.json").read_text())
    assert record["status"] == "failed" and failure.value.summary["stage"] == "connect_verified"


# ---- maestro sync-switch-view-list / validate --------------------------------------------------


def test_switch_view_list_plan_names_the_view_in_the_run_id(tmp_path: Path, monkeypatch, capsys) -> None:
    root = make_workspace(tmp_path)
    _manifest(monkeypatch, root, view="maestro_ext", filename="maestro_ext_manifest.json")
    monkeypatch.setattr(ops, "declared_switch_view_list", lambda m: ["calibre", "schematic"])
    code, out = run_cli(capsys, "maestro", "sync-switch-view-list", "TB_X", "--manifest", "maestro_ext_manifest.json",
                        "--plan", "--workspace", str(root))
    assert code == 0 and out["switch_view_list"] == ["calibre", "schematic"]
    assert out["run_id"].startswith("maestro-TB_X-maestro_ext-switch-view-list-")

    monkeypatch.setattr(ops, "declared_switch_view_list", lambda m: None)
    code, out = run_cli(capsys, "maestro", "sync-switch-view-list", "TB_X", "--manifest", "maestro_ext_manifest.json",
                        "--plan", "--workspace", str(root))
    assert code == 1 and "no switch_view_list" in out["error"]


def test_validate_is_offline_and_hashes_the_manifest(tmp_path: Path, monkeypatch, capsys) -> None:
    root = make_workspace(tmp_path)
    path = _manifest(monkeypatch, root)
    code, out = run_cli(capsys, "maestro", "validate", "TB_X", "--workspace", str(root))
    assert code == 0 and out["status"] == "validated" and out["tests"] == ["sp"]
    assert out["manifest"] == str(path) and len(out["manifest_sha256"]) == 64
    code, out = run_cli(capsys, "maestro", "validate", "TB_X", "--manifest", "../x.json", "--workspace", str(root))
    assert code == 1


# ---- spectre campaign --------------------------------------------------------------------------


def test_spectre_campaign_plan_uses_the_design_manifests_and_a_nanosecond_run_id(tmp_path: Path, monkeypatch, capsys) -> None:
    root = make_workspace(tmp_path)
    design = root / "designs" / "TB_X"
    design.mkdir(parents=True)
    (design / "spectre_manifest.json").write_text("{}")
    (design / "coordinate_examples.json").write_text("{}")
    seen = {}

    def fake_campaign(**kw):
        seen.update(kw)
        return {"status": "validated_dry_run", "run_root": "R", "coordinates": 2}

    monkeypatch.setattr(spectre_ops, "run_campaign", fake_campaign)
    code, out = run_cli(capsys, "spectre", "campaign", "TB_X", "--plan", "--workspace", str(root))
    assert code == 0 and out["status"] == "planned" and out["coordinates"] == 2
    assert re.fullmatch(r"TB_X-spectre-\d{8}T\d{6}\d{9}Z", out["run_id"])
    assert seen["apply"] is False and seen["campaign_path"] == design / "spectre_manifest.json"
    assert seen["coordinates_path"] == design / "coordinate_examples.json"

    code, out = run_cli(capsys, "spectre", "campaign", "TB_X", "--run-id", "R7", "--workspace", str(root))
    assert code == 1 and seen["apply"] is True and out["run_id"] == "R7"   # validated_dry_run is not a finished run

    code, out = run_cli(capsys, "spectre", "campaign", "TB_X", "--run-id", "../R", "--plan", "--workspace", str(root))
    assert code == 1 and "not a path" in out["error"]
    code, out = run_cli(capsys, "spectre", "campaign", "TB_X", "--coordinates", "missing.json", "--plan",
                        "--workspace", str(root))
    assert code == 1 and "does not exist" in out["error"]


# ---- emx load ----------------------------------------------------------------------------------


def test_emx_load_needs_the_emx_section_and_names_workspace_evidence(tmp_path: Path, monkeypatch, capsys) -> None:
    root = make_workspace(tmp_path)
    code, out = run_cli(capsys, "emx", "load", "--plan", "--workspace", str(root))
    assert code == 1 and "[emx]" in out["error"]

    ws = Workspace.at(root)
    monkeypatch.setattr(Workspace, "utc", staticmethod(lambda: "U"))
    object.__setattr__(ws, "config", SimpleNamespace(**{**ws.config.__dict__, "emx": "EMX"}))
    monkeypatch.setattr(emx_ops, "required_files", lambda emx: {"interface_config": Path("/emx/config.il")})
    plan = emx_ops.plan_load(ws)
    assert plan["output"] == str(root / "evidence" / "emx-interface" / "emx-interface-U.json")

    monkeypatch.setattr(emx_ops, "connect_verified", lambda config: SimpleNamespace(client="C", evidence={"probe": 3}))
    monkeypatch.setattr(emx_ops, "load_emx_interface", lambda client, emx: {"process": "nominal"})
    result = emx_ops.load(ws)
    record = json.loads(Path(result["evidence"]).read_text())
    assert record["emx"] == {"process": "nominal"} and record["bridge"] == {"probe": 3}
    with pytest.raises(FileExistsError):
        emx_ops.plan_load(ws)


# ---- oa copy -----------------------------------------------------------------------------------


def test_oa_copy_keeps_the_script_arguments(tmp_path: Path, capsys) -> None:
    root = make_workspace(tmp_path)
    out_path = tmp_path / "copy.json"
    code, out = run_cli(capsys, "oa", "copy", "--source-library", "SRC", "--copy", "cellA:schematic:schematic",
                        "--copy", "L:layout:maskLayout:L2", "--output", str(out_path), "--plan", "--workspace", str(root))
    assert code == 0 and out["target_library"] == LIBRARY and out["output"] == str(out_path)
    assert out["requested_copies"][1] == {"cell": "L", "view": "layout", "view_type": "maskLayout", "target_cell": "L2"}
    with pytest.raises(SystemExit):
        cli.main(["oa", "copy", "--source-library", "SRC", "--copy", "bad", "--output", "x.json"])


def test_oa_copy_keeps_the_failed_record(tmp_path: Path, monkeypatch) -> None:
    ws = Workspace.at(make_workspace(tmp_path))
    output = tmp_path / "evidence" / "copy.json"

    def no_bridge(config, library_name):
        raise ConnectionError("daemon down")

    monkeypatch.setattr(oa_ops, "connect_verified", no_bridge)
    with pytest.raises(OperationFailed) as failure:
        oa_ops.copy_cellviews(ws.config, source_library="SRC", copies=[oa_ops.parse_copy("a:b:c")], output=output)
    record = json.loads(output.read_text())
    assert record["status"] == "failed" and "daemon down" in record["error"] and "finished_at_utc" in record
    assert failure.value.summary["evidence"] == str(output)
    with pytest.raises(FileExistsError):
        oa_ops.copy_cellviews(ws.config, source_library="SRC", copies=[], output=output)
