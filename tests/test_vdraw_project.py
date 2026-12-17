"""The Codify workspace configuration is translated into a Virtuoso Draw project without guessing."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/workspace/create_vdraw_project.py"

FAKE_VDRAW = """#!{python}
import json, sys
from pathlib import Path
args = sys.argv[1:]
out = Path(args[1])
out.mkdir(parents=True, exist_ok=True)
(out / "vdraw.toml").write_text('[project]\\nlibrary = "' + args[args.index("--library") + 1] + '"\\nevidence = "evidence"\\n')
(out / "init_args.json").write_text(json.dumps(args))
"""


def workspace(tmp_path: Path) -> Path:
    (tmp_path / "config").mkdir()
    config = tmp_path / "config/project.toml"
    config.write_text("""
[workspace]
root = ".."
[bridge]
env_file = "private/bridge.env"
[technology]
installed_library = "TECH"
[runs]
root = "runs_area"
[library]
name = "design_lib"
profile = "session_a"
oa_root = "oa/design_lib"
""")
    fake = tmp_path / "fake_vdraw"
    fake.write_text(FAKE_VDRAW.format(python=sys.executable))
    fake.chmod(0o755)
    return config


def test_vdraw_project_uses_the_workspace_identities(tmp_path: Path) -> None:
    config = workspace(tmp_path)
    run = subprocess.run([sys.executable, str(SCRIPT), "--config", str(config), "--vdraw", str(tmp_path / "fake_vdraw"),
                          "--model-file", "models/design.scs", "--model-file", "models/lib.scs:typ", "--var", "stack=1"],
                         capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    out = tmp_path / "vdraw"
    args = json.loads((out / "init_args.json").read_text())
    pairs = dict(zip(args[2::2], args[3::2]))
    assert args[0] == "init" and pairs["--library"] == "design_lib" and pairs["--profile"] == "session_a"
    assert pairs["--technology-library"] == "TECH" and pairs["--env-file"] == "private/bridge.env"
    data = tomllib.loads((out / "vdraw.toml").read_text())
    assert data["simulation"]["model_files"] == [{"file": "models/design.scs"}, {"file": "models/lib.scs", "section": "typ"}]
    assert data["simulation"]["variables"] == {"stack": "1"}
    assert data["codify"]["config"] == str(config.resolve())
    assert data["project"]["evidence"] == "runs_area/vdraw"  # build output on the run root, drawings in the workspace


def test_an_existing_vdraw_project_is_not_overwritten(tmp_path: Path) -> None:
    config = workspace(tmp_path)
    (tmp_path / "vdraw").mkdir()
    (tmp_path / "vdraw/vdraw.toml").write_text("keep me\n")
    run = subprocess.run([sys.executable, str(SCRIPT), "--config", str(config), "--vdraw", str(tmp_path / "fake_vdraw")],
                         capture_output=True, text=True)
    assert run.returncode != 0 and "not overwritten" in run.stderr
    assert (tmp_path / "vdraw/vdraw.toml").read_text() == "keep me\n"
