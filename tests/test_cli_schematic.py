"""codify schematic / netlist / view / library (offline; no Bridge, no OA writes)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from codify_virtuoso import cli
from codify_virtuoso.operations import OperationFailed
from codify_virtuoso.operations import library as lib_ops
from codify_virtuoso.operations import schematic as ops
from codify_virtuoso.workspace.project import Workspace


LIBRARY = "fixture_lib"


def make_workspace(root: Path) -> Path:
    (root / "config").mkdir(parents=True)
    (root / "oa").mkdir()
    (root / "designs").mkdir()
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
raw_run_root = "{root}/runs/raw"
[runs]
root = "{root}/runs"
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
    (root / "config" / "project.toml").write_text(text, encoding="utf-8")
    return root


def run_cli(capsys, *argv: str) -> tuple[int, dict]:
    code = cli.main(list(argv))
    return code, json.loads(capsys.readouterr().out)


def placed_manifest(cell: str = "TB_X", view: str = "schematic") -> dict[str, object]:
    return {
        "schema_version": "0.2", "manifest_level": "schematic", "library": LIBRARY, "cell": cell, "view": view,
        "nets": {"in": {}, "out": {}}, "variables": [],
        "ports": {"in": {"net": "in", "placement": {"xy": [0.0, 0.0], "orientation": "R180"}},
                  "out": {"net": "out", "placement": {"xy": [2.0, 0.0], "orientation": "R0"}}},
        "instances": [{"name": "R0", "lib": LIBRARY, "cell": "fixture_resistor", "view": "symbol",
                       "terms": {"PLUS": "in", "MINUS": "out"}, "params": {},
                       "placement": {"xy": [1.0, 0.0], "orientation": "R0"}}],
    }


def write_manifest(root: Path, cell: str = "TB_X", name: str = "schematic_manifest.json", **kw) -> Path:
    design = root / "designs" / cell
    design.mkdir(parents=True, exist_ok=True)
    path = design / name
    path.write_text(json.dumps(placed_manifest(cell, **kw)))
    return path


# ---- validate (the renderer's offline dry run) -------------------------------------------------


def test_validate_does_not_require_a_workspace_or_create_evidence(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("CODIFY_WORKSPACE", raising=False)
    manifest = tmp_path / "fixture-manifest.json"
    manifest.write_text(json.dumps(placed_manifest("fixture_cell")))
    code, out = run_cli(capsys, "schematic", "validate", str(manifest))
    assert code == 0 and out["status"] == "validated_dry_run"
    assert sorted(path.name for path in tmp_path.iterdir()) == ["fixture-manifest.json"]


def test_validate_rejects_a_mismatched_or_partial_expected_target(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("CODIFY_WORKSPACE", raising=False)
    manifest = tmp_path / "fixture-manifest.json"
    manifest.write_text(json.dumps(placed_manifest("fixture_cell")))
    code, out = run_cli(capsys, "schematic", "validate", str(manifest), "--expected-library", LIBRARY,
                        "--expected-cell", "other_cell", "--expected-view", "schematic")
    assert code == 1 and "manifest target cell must be 'other_cell', observed 'fixture_cell'" in out["error"]
    code, out = run_cli(capsys, "schematic", "validate", str(manifest), "--expected-cell", "fixture_cell")
    assert code == 1 and "supplied together" in out["error"]


@pytest.mark.parametrize("binding", ["N", "N=x", "1N=3", "N=3.5"])
def test_structural_bindings_are_name_equals_integer(binding: str) -> None:
    with pytest.raises(ValueError, match="NAME=INTEGER"):
        ops.parse_bindings([binding])
    with pytest.raises(ValueError, match="duplicate"):
        ops.parse_bindings(["N=3", "N=4"])
    assert ops.parse_bindings(["N=-2", "M=8"]) == {"N": -2, "M": 8}


# ---- schematic create --------------------------------------------------------------------------


def test_create_plan_names_todays_evidence_and_refuses_reuse(tmp_path: Path, capsys) -> None:
    root = make_workspace(tmp_path)
    design = write_manifest(root).parent
    code, out = run_cli(capsys, "schematic", "create", "TB_X", "--plan", "--workspace", str(root))
    assert code == 0 and out["validation"]["status"] == "validated_dry_run"
    assert out["evidence"] == str(design / "evidence" / "schematic-create-schematic_manifest")
    assert out["steps"] == ["render"]

    (design / "evidence" / "schematic-create-schematic_manifest").mkdir(parents=True)
    code, out = run_cli(capsys, "schematic", "create", "TB_X", "--plan", "--workspace", str(root))
    assert code == 1 and "refusing to overwrite" in out["error"]


def test_create_overwrite_plan_numbers_attempts_per_manifest_hash(tmp_path: Path, capsys) -> None:
    root = make_workspace(tmp_path)
    path = write_manifest(root, name="schematic_w5_manifest.json", view="schematic_w5")
    code, out = run_cli(capsys, "schematic", "create", "TB_X", "--manifest", "schematic_w5_manifest.json",
                        "--overwrite", "--plan", "--workspace", str(root))
    assert code == 0 and out["view"] == "schematic_w5"
    import hashlib
    sha16 = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    first = path.parent / "evidence" / f"schematic-overwrite-schematic_w5_manifest-{sha16}-attempt-001"
    assert out["evidence"] == str(first)
    assert out["steps"] == ["pre_schematic_readback", "pre_netlist_readback", "delete_view", "render",
                            "post_schematic_readback", "post_netlist_readback"]
    first.mkdir(parents=True)
    code, out = run_cli(capsys, "schematic", "create", "TB_X", "--manifest", "schematic_w5_manifest.json",
                        "--overwrite", "--plan", "--workspace", str(root))
    assert out["evidence"].endswith("-attempt-002")


def test_create_refuses_another_cell_and_an_unbound_template(tmp_path: Path, capsys) -> None:
    root = make_workspace(tmp_path)
    write_manifest(root, cell="TB_X")
    (root / "designs" / "TB_Y").mkdir()
    (root / "designs" / "TB_Y" / "schematic_manifest.json").write_text(json.dumps(placed_manifest("TB_X")))
    code, out = run_cli(capsys, "schematic", "create", "TB_Y", "--plan", "--workspace", str(root))
    assert code == 1 and "manifest target cell must be 'TB_Y'" in out["error"]

    template = placed_manifest("TB_Z")
    template["structural_parameters"] = {"N": {"type": "integer", "minimum": 3}}
    (root / "designs" / "TB_Z").mkdir()
    (root / "designs" / "TB_Z" / "schematic_manifest.json").write_text(json.dumps(template))
    code, out = run_cli(capsys, "schematic", "create", "TB_Z", "--plan", "--workspace", str(root))
    assert code == 1 and "structural template requires" in out["error"]


def test_create_overwrite_chain_runs_the_wrapper_steps_in_order(tmp_path: Path, monkeypatch) -> None:
    ws = Workspace.at(make_workspace(tmp_path))
    write_manifest(tmp_path)
    calls: list[tuple[str, str]] = []

    def reader(kind):
        def read(config, *, library, cell, view, output, session=None):
            calls.append((kind, output.name))
            return {"status": "ok", "evidence": str(output)}
        return read

    monkeypatch.setattr(ops, "read_schematic", reader("schematic"))
    monkeypatch.setattr(ops, "read_netlist", reader("netlist"))
    monkeypatch.setattr(ops, "delete_saved_view", lambda config, **kw: calls.append(("delete", kw["evidence_dir"].name)))

    def fake_render(config, manifest_path, *, evidence_dir, structural_values, expected):
        calls.append(("render", evidence_dir.name))
        assert expected == {"library": LIBRARY, "cell": "TB_X", "view": "schematic"}
        return {"status": "verified", "evidence": str(evidence_dir)}

    monkeypatch.setattr(ops, "render_manifest", fake_render)
    result = ops.create(ws, "TB_X", overwrite=True)
    assert result["status"] == "schematic_overwrite_completed"
    assert calls == [("schematic", "pre-schematic-readback.json"), ("netlist", "pre-netlist-readback.json"),
                     ("delete", "delete"), ("render", "render"),
                     ("schematic", "post-schematic-readback.json"), ("netlist", "post-netlist-readback.json")]


def test_create_overwrite_chain_stops_at_and_reports_the_failed_step(tmp_path: Path, monkeypatch) -> None:
    ws = Workspace.at(make_workspace(tmp_path))
    write_manifest(tmp_path)
    monkeypatch.setattr(ops, "read_schematic", lambda config, **kw: {"status": "ok"})
    monkeypatch.setattr(ops, "read_netlist", lambda config, **kw: {"status": "ok"})

    def failing_delete(config, **kw):
        raise OperationFailed({"status": "failed", "stage": "delete", "evidence": "D", "error": "held"})

    monkeypatch.setattr(ops, "delete_saved_view", failing_delete)
    monkeypatch.setattr(ops, "render_manifest", lambda *a, **kw: pytest.fail("render after a failed delete"))
    with pytest.raises(OperationFailed) as failure:
        ops.create(ws, "TB_X", overwrite=True)
    assert failure.value.summary["stage"] == "delete_view" and failure.value.summary["error"] == "held"
    assert Path(failure.value.summary["evidence"]).is_dir()


# ---- readbacks ---------------------------------------------------------------------------------


def test_read_plans_keep_todays_readback_names_and_refuse_existing(tmp_path: Path, capsys) -> None:
    root = make_workspace(tmp_path)
    d = root / "designs" / "TB_X"
    for argv, expected in ((("schematic", "read", "TB_X"), d / "schematic-readback.json"),
                           (("schematic", "read", "TB_X", "--view", "schematic_w5"), d / "schematic_w5-readback.json"),
                           (("netlist", "read", "TB_X"), d / "netlist-readback.json"),
                           (("netlist", "read", "TB_X", "--view", "schematic_w5"), d / "schematic_w5-netlist-readback.json")):
        code, out = run_cli(capsys, *argv, "--plan", "--workspace", str(root))
        assert code == 0 and out["output"] == str(expected)
    d.mkdir(parents=True)
    (d / "netlist-readback.json").write_text("{}")
    code, out = run_cli(capsys, "netlist", "read", "TB_X", "--workspace", str(root))
    assert code == 1 and "refusing to overwrite" in out["error"]


def test_image_plan_defaults_under_the_cell_evidence(tmp_path: Path, capsys) -> None:
    root = make_workspace(tmp_path)
    code, out = run_cli(capsys, "schematic", "image", "TB_X", "--view", "schematic_w5", "--plan", "--workspace", str(root))
    image = Path(out["image"])
    assert code == 0 and image.parent == root / "designs" / "TB_X" / "evidence"
    assert image.name.startswith("schematic-image-schematic_w5-") and image.suffix == ".png"
    assert out["record"] == str(image.with_suffix(".json"))


# ---- view delete -------------------------------------------------------------------------------


def test_view_delete_needs_apply_and_names_fresh_evidence(tmp_path: Path, monkeypatch, capsys) -> None:
    root = make_workspace(tmp_path)
    monkeypatch.setattr(lib_ops, "delete_saved_view", lambda *a, **kw: pytest.fail("deleted without --apply"))
    code, out = run_cli(capsys, "view", "delete", "TB_X", "schematic_old", "--workspace", str(root))
    assert code == 1 and "--apply" in out["error"]
    code, out = run_cli(capsys, "view", "delete", "TB_X", "schematic_old", "--plan", "--workspace", str(root))
    assert code == 0 and out["library"] == LIBRARY
    assert Path(out["evidence"]).parent == root / "designs" / "TB_X" / "evidence"
    assert Path(out["evidence"]).name.startswith("view-delete-schematic_old-")


# ---- library -----------------------------------------------------------------------------------


def _oa_cell(root: Path, cell: str, *views: str) -> None:
    for view in views:
        (root / "oa" / cell / view).mkdir(parents=True)
    if not views:
        (root / "oa" / cell).mkdir(parents=True)


def test_reconcile_creates_archives_and_reports_collisions(tmp_path: Path, capsys) -> None:
    root = make_workspace(tmp_path)
    _oa_cell(root, "A", "schematic")
    _oa_cell(root, "B", "layout")
    _oa_cell(root, "EMPTY")
    (root / "oa" / "HIDDEN" / ".oa").mkdir(parents=True)
    for cell in ("B", "GONE", "CLASH"):
        (root / "designs" / cell).mkdir()
    (root / "designs" / "ARCHIVE" / "CLASH").mkdir(parents=True)

    code, out = run_cli(capsys, "library", "reconcile", "--plan", "--workspace", str(root))
    assert out["create"] == ["A"] and out["unchanged"] == ["B"] and out["archive"] == ["GONE"]
    assert [c["cell"] for c in out["collisions"]] == ["CLASH"] and code == 1
    assert not (root / "designs" / "A").exists()

    code, out = run_cli(capsys, "library", "reconcile", "--workspace", str(root))
    assert code == 1 and "--apply is required" in out["error"] and not (root / "designs" / "A").exists()

    code, out = run_cli(capsys, "library", "reconcile", "--apply", "--workspace", str(root))
    assert code == 1 and out["created"] == ["A"] and out["archived"] == ["GONE"]
    assert (root / "designs" / "A").is_dir() and (root / "designs" / "ARCHIVE" / "GONE").is_dir()
    assert (root / "designs" / "CLASH").is_dir()


def test_refresh_replaces_default_readbacks_and_writes_a_status_table(tmp_path: Path, monkeypatch) -> None:
    root = make_workspace(tmp_path)
    ws = Workspace.at(root)
    _oa_cell(root, "A", "schematic")
    _oa_cell(root, "B", "schematic")
    _oa_cell(root, "L", "layout")
    old = root / "designs" / "A" / "schematic-readback.json"
    old.parent.mkdir()
    old.write_text("old")

    class Session:
        evidence = {"probe": "3"}

    monkeypatch.setattr(Workspace, "session", lambda self: Session())

    def fake_read(kind):
        def read(config, *, library, cell, view, output, session=None):
            assert session is not None and not output.exists()
            if cell == "B" and kind == "netlist":
                raise RuntimeError("cannot read")
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text("{}")
            return {"status": "ok", "evidence": str(output)}
        return read

    monkeypatch.setattr(ops, "read_schematic", fake_read("schematic"))
    monkeypatch.setattr(ops, "read_netlist", fake_read("netlist"))
    result = lib_ops.refresh_readbacks(ws)
    batch = Path(result["evidence"])
    assert batch.parent == root / "evidence" / "library-readback-refresh"
    assert batch.name.startswith("library-readback-") and batch.name.endswith("Z") and len(batch.name) == 42
    assert result["status"] == "failed" and result["failed_cells"] == ["B"] and result["schematic_cells"] == 2
    assert (batch / "status.tsv").read_text() == "cell\tschematic\tnetlist\nA\tcomplete\tcomplete\nB\tcomplete\tfailed\n"
    assert old.read_text() == "{}"
    assert "cannot read" in (batch / "logs" / "B.netlist.stderr").read_text()
