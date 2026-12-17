"""`codify layout chain` (offline: a temporary git repository, a fake Bridge, fake Calibre and EMX)."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
from types import SimpleNamespace

import pytest

from codify_virtuoso.operations import chain as ops


# virtuoso-draw runs from its source folder (a sibling checkout); skip without it.
VDRAW_SOURCE = Path(__file__).resolve().parents[2] / "virtuoso-draw"
if not (VDRAW_SOURCE / "virtuoso_draw").is_dir():
    pytest.skip("virtuoso-draw source not found next to codify-virtuoso", allow_module_level=True)
import sys
sys.path.insert(0, str(VDRAW_SOURCE))
from test_cli_signoff import tool_manifest
from test_workspace_cli import LIBRARY, make_workspace, run_cli


RECT = {"id": "r1", "layer": "M1", "box": [[0, 0], [2.0, 0.5]]}


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True).stdout.strip()


def chain_workspace(tmp_path: Path, *, commit: bool = True) -> Path:
    pdk = tmp_path / "pdk"
    (pdk / "bin").mkdir(parents=True)
    for name in ("bin/emx", "strmout", "tech.layermap", "tech.objectmap", "p.proc"):
        (pdk / name).write_text("")
    tables = (f'[layout]\nvdraw_source = "{VDRAW_SOURCE}"\n'
              f'[emx]\nhome = "{pdk}"\nprocess_path = "{pdk}"\nprocess_name = "p.proc"\nuser_parameters = "--key=K"\n'
              f'strmout = "{pdk}/strmout"\nlayermap = "{pdk}/tech.layermap"\nobjectmap = "{pdk}/tech.objectmap"\n')
    root = make_workspace(tmp_path / "ws", layout=tables)
    (root / "vdraw/symbols/_layout").mkdir(parents=True)
    (root / "vdraw/vdraw.toml").write_text(f'[project]\nlibrary = "{LIBRARY}"\n[layout]\ngrid = 0.005\n')
    (root / "vdraw/symbols/_layout/tech.json").write_text(json.dumps({"grid": 0.005, "vias": {}, "layers": []}))
    design = root / "designs" / "C1"
    design.mkdir(parents=True)
    from virtuoso_draw import layout as lay
    layout = {"format": lay.FORMAT, "cell": "C1", "view": "layout_s1_l1_x", "units": "um", "routing": {"rects": [RECT]}}
    (design / "layout.json").write_text(json.dumps(layout))
    (design / "signoff_required.json").write_text(json.dumps(tool_manifest(tmp_path)))
    (design / "emx.json").write_text(json.dumps({"ports": [{"id": "P000", "pin": "A", "reference": False}],
                                                 "sweep_Hz": {"start": 1e9, "stop": 3e11, "step": 1e9},
                                                 "solver_options": ["-e", "1"]}))
    (root / "cds.lib").write_text("")
    git(root, "init", "-q")
    git(root, "-c", "user.email=t@t", "-c", "user.name=t", "add", "designs/C1/layout.json")
    if commit:
        git(root, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "r00: layout")
    return root


ARGS = ("layout", "chain", "C1", "--schematic-view", "schematic_s1")
EMX = ("--stages", "build", "signoff", "emx")


def test_plan_keys_the_folder_by_the_layout_commit(tmp_path: Path, capsys) -> None:
    root = chain_workspace(tmp_path)
    commit = git(root, "rev-parse", "HEAD")
    code, out = run_cli(capsys, *ARGS, "--plan", "--workspace", str(root))
    assert code == 0 and out["status"] == "planned" and out["data"]["commit"] == commit
    assert out["folder"] == str(tmp_path / "ws/runs/chain/C1" / commit[:12])
    assert out["record"] == str(root / "designs/C1/chain" / f"{commit[:12]}.json")
    assert out["view"] == "layout_s1_l1_x" and out["stages"] == ["build", "signoff"]
    assert "emx_settings" not in out
    assert out["data"]["path"] == "designs/C1/layout.json" and out["supersedes"] == []


def test_uncommitted_or_modified_data_is_refused(tmp_path: Path, capsys) -> None:
    root = chain_workspace(tmp_path, commit=False)
    git(root, "rm", "-q", "--cached", "designs/C1/layout.json")
    code, out = run_cli(capsys, *ARGS, "--plan", "--workspace", str(root))
    assert code == 1 and "not tracked" in out["error"]

    root = chain_workspace(tmp_path / "b")
    path = root / "designs/C1/layout.json"
    path.write_text(path.read_text().replace("2.0", "3.0"))
    code, out = run_cli(capsys, *ARGS, "--plan", "--workspace", str(root))
    assert code == 1 and "uncommitted changes" in out["error"]


@pytest.mark.parametrize("extra, message", [
    (("--stages", "signoff"), "stages run in order from build"),
    (("--stages", "build", "emx"), "stages run in order from build"),
])
def test_stages_run_in_order(tmp_path: Path, capsys, extra, message) -> None:
    root = chain_workspace(tmp_path)
    code, out = run_cli(capsys, *ARGS, *extra, "--plan", "--workspace", str(root))
    assert code == 1 and message in out["error"]


def test_signoff_needs_a_schematic_view_and_build_alone_does_not(tmp_path: Path, capsys) -> None:
    root = chain_workspace(tmp_path)
    code, out = run_cli(capsys, "layout", "chain", "C1", "--plan", "--workspace", str(root))
    assert code == 1 and "--schematic-view" in out["error"]
    code, out = run_cli(capsys, "layout", "chain", "C1", "--stages", "build", "--plan", "--workspace", str(root))
    assert code == 0 and "signoff_manifest" not in out


def test_emx_settings_take_the_key_from_config_and_refuse_extra_fields(tmp_path: Path) -> None:
    from codify_virtuoso.workspace.project import Workspace

    root = chain_workspace(tmp_path)
    ws = Workspace.at(root)
    settings = ops.emx_settings(ws, root / "designs/C1/emx.json")
    assert settings["solver_options"] == ["-e", "1", "--key=K"] and settings["executable"].endswith("pdk/bin/emx")
    (root / "designs/C1/emx.json").write_text(json.dumps({"ports": [], "sweep_Hz": {}, "solver_options": [], "raw_run": "/x"}))
    with pytest.raises(ValueError, match="unknown"):
        ops.emx_settings(ws, root / "designs/C1/emx.json")


def fake_cadence(monkeypatch, tmp_path: Path, *, readback_equal: bool = True, lvs: str = "CORRECT") -> dict:
    calls: dict = {"built": []}
    monkeypatch.setattr(ops, "connect_verified", lambda config: SimpleNamespace(evidence={"probe_output": "3"}, client=None))
    monkeypatch.setattr(ops, "_evaluate", lambda *a: None)          # the view does not exist yet

    import virtuoso_draw.backends.bridge_worker as worker

    def build(client, plan_json, evidence, replace=False):
        plan = json.loads(Path(plan_json).read_text())
        Path(evidence).mkdir()
        readback = {"plan": plan} if readback_equal else {"plan": None}
        (Path(evidence) / "readback.json").write_text(json.dumps(readback))
        calls["built"].append(plan["view"])
        return {"status": "built", "readback": str(Path(evidence) / "readback.json")}

    monkeypatch.setattr(worker, "op_build_layout", build)
    from virtuoso_draw import layout as lay
    monkeypatch.setattr(lay, "compare", lambda plan, readback, tech=None: [] if readback["plan"] == plan else ["rect r1 missing"])
    monkeypatch.setattr(ops, "run_drc_lvs_check", lambda **kw: {"checks": {"drc": {"verdict": "clean"}, "lvs": {"verdict": lvs}}})

    def gds(ws, cell, layout_view, run_dir):
        run_dir.mkdir()
        (run_dir / f"{cell}.gds").write_bytes(b"GDS")
        return {"gds": str(run_dir / f"{cell}.gds"), "gds_sha256": __import__("hashlib").sha256(b"GDS").hexdigest()}

    monkeypatch.setattr(ops.emx_ops, "gds", gds)
    monkeypatch.setattr(ops.emx_ops, "cadence_cshrc", lambda ws: tmp_path / "pdk" / "p.proc")

    def solve(input_path):
        raw = Path(json.loads(Path(input_path).read_text())["raw_run"])
        calls.setdefault("solved", []).append(str(raw))
        raw.mkdir()
        (raw / "network.s1p").write_text("")
        return {"status": "completed", "outputs": [str(raw / "network.s1p")]}

    monkeypatch.setattr(ops, "execute_emx", solve)
    return calls


def test_default_run_stops_after_signoff_without_emx(tmp_path: Path, capsys, monkeypatch) -> None:
    root = chain_workspace(tmp_path)
    calls = fake_cadence(monkeypatch, tmp_path)
    code, out = run_cli(capsys, *ARGS, "--workspace", str(root))
    assert code == 0 and out["status"] == "completed", out
    assert out["stages"] == {"build": "verified", "signoff": "passed"} and "solved" not in calls


def test_run_writes_one_record_per_commit_and_its_copy(tmp_path: Path, capsys, monkeypatch) -> None:
    root = chain_workspace(tmp_path)
    calls = fake_cadence(monkeypatch, tmp_path)
    code, out = run_cli(capsys, *ARGS, *EMX, "--workspace", str(root))
    assert code == 0 and out["status"] == "completed", out
    assert out["stages"] == {"build": "verified", "signoff": "passed", "emx": "completed"}
    assert calls["built"] == ["layout_s1_l1_x"] and out["touchstone"][0].endswith("/emx/network.s1p")
    record = json.loads(Path(out["record"]).read_text())
    copy = root / "designs/C1/chain" / f"{record['data']['commit12']}.json"
    assert json.loads(copy.read_text()) == record and record["data"]["sha256"]
    spec = json.loads(Path(record["stages"]["emx"]["input"]).read_text())
    assert spec["solver_options"][-1] == "--key=K" and spec["raw_run"].endswith("/emx")

    code, out = run_cli(capsys, *ARGS, *EMX, "--workspace", str(root))
    assert code == 1 and "--replace" in out["error"]
    code, out = run_cli(capsys, *ARGS, *EMX, "--replace", "--workspace", str(root))
    assert code == 0 and json.loads(Path(out["record"]).read_text())["superseded"]


def test_a_readback_mismatch_stops_before_signoff(tmp_path: Path, capsys, monkeypatch) -> None:
    root = chain_workspace(tmp_path)
    fake_cadence(monkeypatch, tmp_path, readback_equal=False)
    code, out = run_cli(capsys, *ARGS, "--workspace", str(root))
    assert code == 1 and out["status"] == "stopped" and out["stages"]["build"] == "mismatch"
    assert out["stages"]["signoff"] == "pending" and "differs from the plan" in out["error"]


def test_lvs_not_correct_stops_before_emx(tmp_path: Path, capsys, monkeypatch) -> None:
    root = chain_workspace(tmp_path)
    fake_cadence(monkeypatch, tmp_path, lvs="INCORRECT")
    code, out = run_cli(capsys, *ARGS, *EMX, "--workspace", str(root))
    assert code == 1 and out["stages"] == {"build": "verified", "signoff": "not_passed", "emx": "pending"}
