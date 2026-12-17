"""Workspace discovery, layout names, and the `codify` CLI (offline; no Bridge, no Spectre)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from codify_virtuoso import cli
from codify_virtuoso.operations import OperationFailed
from codify_virtuoso.operations import maestro as ops
from codify_virtuoso.workspace.project import Workspace, WorkspaceNotFound


LIBRARY = "fixture_lib"


def make_workspace(root: Path, *, layout: str = "", maestro: bool = True) -> Path:
    (root / "config").mkdir(parents=True)
    runs = root / "runs"
    text = f"""
[workspace]
root = ".."
[bridge]
env_file = "{root}/private/bridge.env"
require_live_window = true
probe_skill = "1+2"
probe_expected_output = "3"
[technology]
logical_library = "tech"
installed_library = "tech"
[reader]
default_view = "schematic"
evidence_root = "evidence"
[renderer]
raw_run_root = "{runs}/raw"
[runs]
root = "{runs}"
local_registry_root = "run-registry"
[inventory]
library_inventory = "evidence/library-inventory.json"
[design]
root = "designs"
[library]
name = "{LIBRARY}"
profile = "fixture_profile"
oa_root = "{root}/oa"
[spectre]
cadence_cshrc_env = "VB_CSHRC"
pdk_runtime_csh = "config/runtime.csh"
model_root = "{root}/models"
beol_stack = "STACK"
"""
    if maestro:
        text += f'[maestro]\nresults_root = "{root}/sim"\npsf_bin = "{root}/bin/psf"\n'
    (root / "config" / "project.toml").write_text(text + layout, encoding="utf-8")
    return root


def run_cli(capsys, *argv: str) -> tuple[int, dict]:
    code = cli.main(list(argv))
    return code, json.loads(capsys.readouterr().out)


# ---- discovery ---------------------------------------------------------------------------------


def test_discovery_order_explicit_then_env_then_walk_up(tmp_path: Path) -> None:
    a = make_workspace(tmp_path / "a")
    b = make_workspace(tmp_path / "b")
    nested = a / "tasks" / "T1"
    nested.mkdir(parents=True)

    assert Workspace.discover(cwd=nested, environ={}).root == a
    assert Workspace.discover(cwd=nested, environ={"CODIFY_WORKSPACE": str(b)}).root == b
    assert Workspace.discover(b / "config" / "project.toml", cwd=nested, environ={"CODIFY_WORKSPACE": str(a)}).root == b


def test_no_workspace_names_the_init_command(tmp_path: Path) -> None:
    with pytest.raises(WorkspaceNotFound, match="codify workspace init"):
        Workspace.discover(cwd=tmp_path, environ={})


# ---- names and layout --------------------------------------------------------------------------


def test_default_layout_keeps_todays_evidence_names(tmp_path: Path) -> None:
    ws = Workspace.at(make_workspace(tmp_path))
    d = tmp_path / "designs" / "TB_X"
    assert ws.design_dir("TB_X") == d
    assert ws.path("schematic_readback", cell="TB_X", kind="schematic") == d / "schematic-readback.json"
    assert ws.path("schematic_readback", cell="TB_X", view="schematic_lumped", kind="schematic") == d / "schematic_lumped-readback.json"
    assert ws.path("netlist_readback", cell="TB_X", kind="schematic") == d / "netlist-readback.json"
    assert ws.path("netlist_readback", cell="TB_X", view="w5", kind="schematic") == d / "w5-netlist-readback.json"
    assert ws.path("maestro_readback", cell="TB_X", utc="U") == d / "evidence" / "maestro-readback-manifest-U.json"
    assert ws.path("maestro_readback", cell="TB_X", view="maestro_r1", utc="U") == d / "evidence" / "maestro-readback-manifest-maestro_r1-U.json"
    assert ws.run_id("TB_X", "l2", utc="U") == "maestro-TB_X-l2-U"
    assert ws.run_id("TB_X", "l4", view="maestro_r1", utc="U") == "maestro-TB_X-maestro_r1-l4-U"


def test_layout_override_and_unknown_keys(tmp_path: Path) -> None:
    root = make_workspace(tmp_path / "ok", layout='[layout]\ndesign_dir = "{design_root}/cells/{cell}"\n')
    assert Workspace.at(root).design_dir("C") == root / "designs" / "cells" / "C"
    bad = make_workspace(tmp_path / "bad", layout='[layout]\ndesign_folder = "x"\n')
    with pytest.raises(ValueError, match="unknown \\[layout\\] keys"):
        Workspace.at(bad)


@pytest.mark.parametrize("value", ["", "../x", "a/b", "/abs", "-flag"])
def test_names_are_never_paths(value: str) -> None:
    with pytest.raises(ValueError):
        Workspace.name(value)


def test_fresh_and_next_attempt(tmp_path: Path) -> None:
    first = tmp_path / "maestro-create-m"
    assert Workspace.next_attempt(first, lambda n: tmp_path / f"m-attempt-{n:03d}") == first
    first.mkdir()
    (tmp_path / "m-attempt-002").mkdir()
    assert Workspace.next_attempt(first, lambda n: tmp_path / f"m-attempt-{n:03d}") == tmp_path / "m-attempt-003"
    with pytest.raises(FileExistsError):
        Workspace.fresh(first)


# ---- CLI ---------------------------------------------------------------------------------------


COMMANDS = {"ask load", "ask attach", "ask send", "ask pending", "ask highlight", "ask clear", "ask look", "ask fill", "ask extend", "ask chop", "ask vias", "ask stretch",
            "deck run", "deck read", "maestro run", "maestro create", "maestro apply-point",
            "maestro convert-history", "maestro read", "maestro sync-corners", "maestro sync-switch-view-list",
            "maestro validate", "workspace init", "workspace check", "workspace dialogs", "schematic create", "schematic validate", "schematic read",
            "schematic image", "netlist read", "view delete", "library refresh-readbacks", "library reconcile",
            "signoff run", "signoff check", "signoff calibre-view", "layout inventory", "spectre campaign",
            "emx load", "emx gds", "emx run", "pex run", "layout chain", "oa copy"}


def test_command_catalog_lists_every_command(capsys) -> None:
    code, out = run_cli(capsys, "commands", "--json")
    assert code == 0
    names = {item["command"] for item in out["commands"]}
    assert COMMANDS | {"commands"} == names
    run = next(item for item in out["commands"] if item["command"] == "maestro run")
    assert {"cell", "manifest", "timeout", "plan"} == {arg["name"] for arg in run["arguments"]}


def test_missing_workspace_is_a_json_preflight_failure(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("CODIFY_WORKSPACE", raising=False)
    code, out = run_cli(capsys, "maestro", "run", "TB_X", "--plan")
    assert code == 1 and out["status"] == "failed" and out["stage"] == "preflight"


def test_workspace_option_works_before_or_after_the_command(tmp_path: Path, capsys) -> None:
    root = make_workspace(tmp_path)
    for argv in (("--workspace", str(root), "maestro", "run", "TB_X", "--plan"),
                 ("maestro", "run", "TB_X", "--plan", "--workspace", str(root))):
        code, out = run_cli(capsys, *argv)
        assert code == 0 and out["workspace"]["root"] == str(root)


def test_maestro_run_plan_takes_the_view_from_the_manifest(tmp_path: Path, capsys) -> None:
    root = make_workspace(tmp_path)
    code, out = run_cli(capsys, "maestro", "run", "TB_X", "--plan", "--workspace", str(root))
    assert out["view"] == "maestro" and out["source_manifest"] is None
    assert out["l2_run_id"].startswith("maestro-TB_X-l2-")

    design = root / "designs" / "TB_X"
    design.mkdir(parents=True)
    (design / "maestro_r1_manifest.json").write_text(json.dumps({"maestro": {"view": "maestro_r1"}}))
    code, out = run_cli(capsys, "maestro", "run", "TB_X", "--manifest", "maestro_r1_manifest.json", "--plan",
                        "--workspace", str(root))
    assert code == 0 and out["view"] == "maestro_r1"
    assert out["l4_run_id"].startswith("maestro-TB_X-maestro_r1-l4-")
    assert "maestro-readback-manifest-maestro_r1-" in out["readback_copy"]

    code, out = run_cli(capsys, "maestro", "run", "TB_X", "--manifest", "missing.json", "--plan", "--workspace", str(root))
    assert code == 1 and "does not exist" in out["error"]


def _fixture_manifest(monkeypatch, root: Path, cell: str = "TB_X", view: str = "maestro") -> Path:
    design = root / "designs" / cell
    design.mkdir(parents=True, exist_ok=True)
    path = design / "maestro_manifest.json"
    path.write_text("{}\n")
    manifest = {"oa": {"library": LIBRARY, "cell": cell, "view": "schematic"},
                "maestro": {"library": LIBRARY, "cell": cell, "view": view}}
    monkeypatch.setattr(ops, "load_manifest", lambda _path: manifest)
    return design


def test_create_plan_names_attempts_and_overwrite_evidence(tmp_path: Path, monkeypatch, capsys) -> None:
    root = make_workspace(tmp_path)
    design = _fixture_manifest(monkeypatch, root)
    code, out = run_cli(capsys, "maestro", "create", "TB_X", "--plan", "--workspace", str(root))
    assert code == 0 and out["evidence"] == str(design / "evidence" / "maestro-create-maestro_manifest")
    (design / "evidence" / "maestro-create-maestro_manifest").mkdir(parents=True)
    code, out = run_cli(capsys, "maestro", "create", "TB_X", "--plan", "--workspace", str(root))
    assert out["evidence"].endswith("maestro-create-maestro_manifest-attempt-002")

    code, out = run_cli(capsys, "maestro", "create", "TB_X", "--overwrite", "--plan", "--workspace", str(root))
    assert code == 0
    assert out["steps"] == ["l2_readback_before", "delete_view", "create_view", "l2_readback_after"]
    assert "/maestro-overwrite-maestro_manifest-" in out["evidence"] and out["evidence"].endswith("-attempt-001")
    assert out["pre_run_id"].startswith("TB_X-maestro-pre-overwrite-") and out["pre_run_id"].endswith("-attempt-1")


def test_create_refuses_a_manifest_for_another_cell(tmp_path: Path, monkeypatch, capsys) -> None:
    root = make_workspace(tmp_path)
    _fixture_manifest(monkeypatch, root, cell="TB_X")
    (root / "designs" / "TB_Y").mkdir()
    (root / "designs" / "TB_Y" / "maestro_manifest.json").write_text("{}\n")
    code, out = run_cli(capsys, "maestro", "create", "TB_Y", "--plan", "--workspace", str(root))
    assert code == 1 and "must be 'TB_Y'" in out["error"]


def test_convert_history_plan_refuses_latest_and_names_the_out_root(tmp_path: Path, capsys) -> None:
    root = make_workspace(tmp_path)
    code, out = run_cli(capsys, "maestro", "convert-history", "TB_X", "latest", "--plan", "--workspace", str(root))
    assert code == 1 and "never" in out["error"]

    point = root / "sim" / LIBRARY / "TB_X" / "maestro" / "results" / "maestro" / "Interactive.3" / "1"
    (point / "sp_diff" / "psf").mkdir(parents=True)
    code, out = run_cli(capsys, "maestro", "convert-history", "TB_X", "Interactive.3", "--plan", "--workspace", str(root))
    assert code == 0 and out["tests"] == ["sp_diff"]
    assert Path(out["out_root"]).parent == root / "runs"
    assert Path(out["out_root"]).name.startswith("maestro-TB_X-Interactive.3-psf-ascii-")


def test_convert_history_needs_the_maestro_section(tmp_path: Path, capsys) -> None:
    root = make_workspace(tmp_path, maestro=False)
    code, out = run_cli(capsys, "maestro", "convert-history", "TB_X", "Interactive.0", "--plan", "--workspace", str(root))
    assert code == 1 and "[maestro]" in out["error"]


def test_deck_run_plan_validates_every_edit_offline(tmp_path: Path, capsys) -> None:
    root = make_workspace(tmp_path)
    (tmp_path / "decks").mkdir()
    (tmp_path / "decks" / "dc.scs").write_text("parameters VDD=1.0\n")
    cases = {"kind": "deck_experiment_cases_v1",
             "source": {"decks": {"dc_op": "decks/dc.scs"}, "required_raw_files": {"dc_op": ["dcOp.dc"]}},
             "cases": {"v33": {"tests": ["dc_op"], "edits": [{"kind": "parameters", "values": {"VDD": "3.3"}}]}}}
    path = tmp_path / "cases.json"
    path.write_text(json.dumps(cases))
    code, out = run_cli(capsys, "deck", "run", str(path), "R1", "--plan", "--workspace", str(root))
    assert code == 0 and out["run_root"] == str(root / "runs" / "raw" / "R1") and out["cases"] == {"v33": ["dc_op"]}

    code, out = run_cli(capsys, "deck", "run", str(path), "../R1", "--plan", "--workspace", str(root))
    assert code == 1 and "not a path" in out["error"]


def test_workspace_check_without_a_workspace_checks_the_machine(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("CODIFY_WORKSPACE", raising=False)
    code, out = run_cli(capsys, "workspace", "check", "--offline")
    assert out["workspace"] is None and {c["name"] for c in out["checks"]} >= {"python", "codify_virtuoso"}


# ---- the run chain -----------------------------------------------------------------------------


def test_run_chain_checks_l4_against_the_kept_readback_copy(tmp_path: Path, monkeypatch) -> None:
    ws = Workspace.at(make_workspace(tmp_path))
    raw_readback = tmp_path / "l2" / "readback-manifest.json"
    raw_readback.parent.mkdir()
    raw_readback.write_text('{"setup_sha256": "abc"}')
    calls = {}

    def fake_read(config, **kw):
        calls["l2"] = kw
        return {"status": "l2_maestro_readback_complete", "readback_manifest": str(raw_readback)}

    def fake_run(config, **kw):
        calls["l4"] = kw
        assert kw["readback_manifest"].read_text() == raw_readback.read_text()
        return {"status": "l4_completed", "evidence": "E", "setup_sha256": "abc",
                "executions": {"sp": {"history": "Interactive.1", "status": "completed", "results_dir": "R"}}}

    monkeypatch.setattr(ops, "read_saved_setup", fake_read)
    monkeypatch.setattr(ops, "run_saved_setup", fake_run)
    result = ops.read_and_run(ws, "TB_X", timeout_s=30)
    assert result["status"] == "l4_completed" and result["executions"]["sp"]["history"] == "Interactive.1"
    assert Path(result["readback_manifest"]).parent == tmp_path / "designs" / "TB_X" / "evidence"
    assert calls["l2"]["run_id"].replace("-l2-", "-l4-") == calls["l4"]["run_id"] and calls["l4"]["timeout_s"] == 30


def test_run_chain_reports_the_failed_stage(tmp_path: Path, monkeypatch) -> None:
    ws = Workspace.at(make_workspace(tmp_path))

    def failing_read(config, **kw):
        raise OperationFailed({"status": "failed", "stage": "read_saved_setup", "error": "no view"})

    monkeypatch.setattr(ops, "read_saved_setup", failing_read)
    with pytest.raises(OperationFailed) as failure:
        ops.read_and_run(ws, "TB_X")
    assert failure.value.summary["stage"] == "l2_readback" and failure.value.summary["error"] == "no view"


def test_maestro_read_takes_an_explicit_run_id(capsys) -> None:
    code, out = run_cli(capsys, "commands", "--json")
    read = next(item for item in out["commands"] if item["command"] == "maestro read")
    assert {"cell", "manifest", "view", "run_id"} == {arg["name"] for arg in read["arguments"]}


def test_manifest_may_be_an_explicit_path_outside_the_design_dir(tmp_path: Path) -> None:
    ws = Workspace.at(make_workspace(tmp_path / "ws"))
    shared = tmp_path / "shared" / "drc_lvs.json"
    shared.parent.mkdir()
    shared.write_text("{}")
    assert ws.design_file("C", str(shared), default_key="signoff_manifest") == shared.resolve()
    with pytest.raises(FileNotFoundError):
        ws.design_file("C", str(tmp_path / "shared" / "missing.json"), default_key="signoff_manifest")
    with pytest.raises(ValueError):
        ws.design_file("C", "..json", default_key="signoff_manifest")
