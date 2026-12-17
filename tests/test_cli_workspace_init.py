"""codify workspace init / check with blank PDK fields (offline; the Bridge gate is faked)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tomllib
from types import SimpleNamespace

import pytest

from codify_virtuoso import cli
from codify_virtuoso.cli import workspace as cli_workspace
from codify_virtuoso.config import PDK_FIELDS, PdkFieldsBlank, load_project_config
from codify_virtuoso.workspace.project import Workspace


ROOT = Path(__file__).parents[1]
SECRET = "VB_SECRET_TOKEN=do-not-print"


def run_cli(capsys, *argv: str) -> tuple[int, dict]:
    code = cli.main(list(argv))
    return code, json.loads(capsys.readouterr().out)


def site(tmp_path: Path) -> dict[str, Path]:
    oa = tmp_path / "oa" / "lib"
    oa.mkdir(parents=True)
    env = tmp_path / "secure" / "bridge.env"
    env.parent.mkdir()
    env.write_text(SECRET + "\n")
    env.chmod(0o600)
    return {"oa": oa, "env": env, "runs": tmp_path / "runs", "ws": tmp_path / "ws"}


def init_args(s: dict[str, Path], *extra: str) -> list[str]:
    return ["workspace", "init", str(s["ws"]), "--library", "lib_a", "--profile", "prof_a",
            "--oa-root", str(s["oa"]), "--run-root", str(s["runs"]), *extra]


def fill_pdk(config: Path) -> None:
    text = config.read_text()
    for (section, key), value in zip(PDK_FIELDS, ("tech", "tech", "VB_CSHRC", "config/runtime.csh", "/abs/models", "STACK")):
        text = text.replace(f'[{section}]', f'[{section}]', 1)
        text = text.replace(f'{key} = ""', f'{key} = "{value}"', 1)
    config.write_text(text)


def test_plan_writes_nothing_and_lists_the_blank_pdk_fields(tmp_path: Path, capsys) -> None:
    s = site(tmp_path)
    code, out = run_cli(capsys, *init_args(s, "--bridge-env", str(s["env"]), "--plan"))
    assert code == 0 and out["status"] == "planned" and not s["ws"].exists()
    assert out["pdk_blank"] == [f"{a}.{b}" for a, b in PDK_FIELDS] + ["signoff.calibre_cellmap"]
    assert 'name = "lib_a"' in out["text"] and 'model_root = ""' in out["text"]


def test_init_writes_the_one_descriptor_and_refuses_to_overwrite(tmp_path: Path, capsys) -> None:
    s = site(tmp_path)
    code, out = run_cli(capsys, *init_args(s, "--bridge-env", str(s["env"]), "--maestro-results-root", str(tmp_path / "sim")))
    config = s["ws"] / "config" / "project.toml"
    assert code == 0 and out["status"] == "initialized" and config.is_file()
    assert (s["ws"] / "designs").is_dir() and (s["ws"] / "evidence").is_dir()
    assert not (s["ws"] / "config" / "user_defined.toml").exists() and not (s["ws"] / "design").exists()
    assert stat.S_IMODE(config.stat().st_mode) == 0o644
    raw = tomllib.loads(config.read_text())
    assert raw["library"] == {"name": "lib_a", "profile": "prof_a", "oa_root": str(s["oa"])}
    assert raw["renderer"]["raw_run_root"] == str(s["runs"] / "raw") and raw["maestro"]["psf_bin"] == ""

    with pytest.raises(PdkFieldsBlank) as blank:
        load_project_config(config)
    assert blank.value.fields == [f"{a}.{b}" for a, b in PDK_FIELDS]

    fill_pdk(config)
    ws = Workspace.at(s["ws"])
    assert ws.root == s["ws"].resolve() and ws.config.design_root == s["ws"].resolve() / "designs"
    assert ws.config.maestro.psf_bin is None and ws.config.signoff.calibre_cellmap is None

    code, out = run_cli(capsys, *init_args(s, "--bridge-env", str(s["env"])))
    assert code == 1 and "refusing to overwrite" in out["error"]


@pytest.mark.parametrize("change, message", [
    (lambda s: ["--oa-root", "relative/lib"], "must be absolute"),
    (lambda s: ["--oa-root", str(s["oa"].parent / "missing")], "does not exist"),
])
def test_init_requires_an_existing_absolute_oa_root(tmp_path: Path, capsys, change, message) -> None:
    s = site(tmp_path)
    argv = init_args(s, "--bridge-env", str(s["env"]))
    i = argv.index("--oa-root")
    argv[i:i + 2] = change(s)
    code, out = run_cli(capsys, *argv)
    assert code == 1 and message in out["error"] and not s["ws"].exists()


def test_bridge_env_source_is_copied_private_and_never_printed(tmp_path: Path, capsys) -> None:
    s = site(tmp_path)
    code = cli.main(init_args(s, "--bridge-env-source", str(s["env"])))
    printed = capsys.readouterr().out
    copy = s["ws"] / "private" / "bridge.env"
    assert code == 0 and copy.read_text() == SECRET + "\n" and SECRET not in printed
    assert stat.S_IMODE(copy.stat().st_mode) == 0o600
    assert tomllib.loads((s["ws"] / "config/project.toml").read_text())["bridge"]["env_file"] == str(copy.resolve())


def test_check_reports_blank_pdk_fields_and_still_probes_bridge(tmp_path: Path, capsys, monkeypatch) -> None:
    s = site(tmp_path)
    cli.main(init_args(s, "--bridge-env", str(s["env"])))
    capsys.readouterr()

    code, out = run_cli(capsys, "workspace", "check", "--offline", "--workspace", str(s["ws"]))
    assert code == 1 and out["status"] == "blocked" and "bridge" not in out
    assert out["pdk_blank"][0] == "technology.logical_library" and out["workspace"]["config"].endswith("project.toml")

    probed = {}
    monkeypatch.setattr(cli_workspace, "verify_bridge_connection",
                        lambda **kw: probed.update(kw) or SimpleNamespace(evidence={"resolved_profile": kw["expected_profile"]}))
    code, out = run_cli(capsys, "workspace", "check", "--workspace", str(s["ws"]))
    assert out["bridge"] == {"status": "ok", "resolved_profile": "prof_a"} and probed["env_file"] == s["env"].resolve()

    code, out = run_cli(capsys, "maestro", "run", "TB", "--plan", "--workspace", str(s["ws"]))
    assert code == 1 and out["stage"] == "preflight" and "fill the blank PDK fields" in out["error"]


def test_bridge_lifecycle_plan_reads_project_toml(tmp_path: Path, capsys) -> None:
    s = site(tmp_path)
    cli.main(init_args(s, "--bridge-env", str(s["env"])))
    capsys.readouterr()
    done = subprocess.run([sys.executable, str(ROOT / "scripts/workspace/configure_bridge_environment.py"),
                           "--action", "status", "--config", str(s["ws"] / "config/project.toml")],
                          capture_output=True, text=True, env={**os.environ, "PYTHONPATH": str(ROOT / "src")})
    plan = json.loads(done.stdout)
    assert done.returncode == 0 and plan["status"] == "planned" and plan["profile"] == "prof_a"
