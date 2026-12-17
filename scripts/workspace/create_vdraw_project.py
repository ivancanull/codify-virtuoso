#!/usr/bin/env python3
"""Create a Virtuoso Draw (`vdraw`) project inside a Codify design workspace.

Virtuoso Draw draws schematics as data with explicit placement and real wires,
checks and grades them offline, and builds them in Virtuoso exactly as drawn.
This script translates the workspace's Codify configuration (library, Bridge
env file and profile, technology library, OA root) into a `vdraw.toml`, so the
same identities are used and nothing is configured twice.

Storage follows Codify: the defined files (drawings, reference netlists, review
comments, edit history and each build's compact record) stay in the workspace;
build output (plans, readback, netlists, simulation results, images) goes under
the configured run root, `<[runs] root>/vdraw`, unless --evidence says otherwise.

    scripts/workspace/create_vdraw_project.py --config <workspace>/config/project.toml \
        --catalog <device catalog JSON> --model-file <models.scs> --model-file <lib.scs>:<section> \
        [--var NAME=VALUE ...] [--out <workspace>/vdraw] [--vdraw <path to vdraw>] [--bridge-python <python>]

Every value comes from the configuration or an explicit option; nothing is
guessed. An existing `vdraw.toml` is never overwritten.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tomllib
from typing import Any


def _toml_string(value: str) -> str:
    return json.dumps(value)


def plan(config_path: Path, args: argparse.Namespace) -> dict[str, Any]:
    """The `vdraw init` arguments and extra tables, from the Codify configuration plus explicit options."""
    config = tomllib.loads(config_path.read_text(encoding="utf-8"))
    workspace = (config_path.parent / config.get("workspace", {}).get("root", "..")).resolve()
    library = config.get("library", {})
    bridge = config.get("bridge", {})
    technology = config.get("technology", {})
    values = {
        "library": args.library or library.get("name"),
        "profile": args.profile or library.get("profile"),
        "env_file": args.env_file or bridge.get("env_file"),
        "technology_library": args.technology_library or technology.get("installed_library"),
        "oa_root": args.oa_root or library.get("oa_root"),
    }
    missing = [key for key, value in values.items() if not value]
    if missing:
        raise SystemExit(f"{config_path} does not give {', '.join(missing)}; pass them explicitly")
    out = (args.out or workspace / "vdraw").resolve()
    runs_root = config.get("runs", {}).get("root")
    evidence = args.evidence or (Path(runs_root) / "vdraw" if runs_root else None)
    init = ["init", str(out), "--library", values["library"], "--profile", values["profile"],
            "--env-file", str(values["env_file"]), "--technology-library", values["technology_library"],
            "--oa-root", str(values["oa_root"]), "--bridge-python", str(args.bridge_python or sys.executable),
            "--port", str(args.port)]
    if args.catalog:
        init += ["--catalog", str(args.catalog.resolve())]
    models = []
    for item in args.model_file or []:
        file, _, section = item.partition(":")
        models.append({"file": file, **({"section": section} if section else {})})
    variables = dict(v.split("=", 1) for v in args.var or [])
    return {"out": out, "init": init, "models": models, "variables": variables, "workspace": workspace,
            "values": values, "evidence": evidence}


def extra_tables(p: dict[str, Any], config_path: Path) -> str:
    lines = ["", "# Added by codify-virtuoso scripts/workspace/create_vdraw_project.py"]
    if p["models"] or p["variables"]:
        lines.append("[simulation]")
        if p["models"]:
            entries = ", ".join("{ file = " + _toml_string(m["file"]) +
                                (", section = " + _toml_string(m["section"]) if "section" in m else "") + " }"
                                for m in p["models"])
            lines.append(f"model_files = [{entries}]")
        if p["variables"]:
            lines.append("variables = { " + ", ".join(f"{k} = {_toml_string(v)}" for k, v in p["variables"].items()) + " }")
        lines.append("")
    lines += ["[codify]", f"config = {_toml_string(str(config_path.resolve()))}",
              f"workspace = {_toml_string(str(p['workspace']))}", ""]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", type=Path, required=True, help="the workspace's Codify project TOML")
    parser.add_argument("--out", type=Path, help="vdraw project folder (default: <workspace>/vdraw)")
    parser.add_argument("--evidence", type=Path, help="build output folder (default: <[runs] root>/vdraw)")
    parser.add_argument("--catalog", type=Path, help="device catalog JSON for the device map")
    parser.add_argument("--model-file", action="append", metavar="FILE[:SECTION]", help="Spectre model include (repeatable)")
    parser.add_argument("--var", action="append", metavar="NAME=VALUE", help="global simulation variable (repeatable)")
    parser.add_argument("--library"); parser.add_argument("--profile"); parser.add_argument("--env-file")
    parser.add_argument("--technology-library"); parser.add_argument("--oa-root")
    parser.add_argument("--bridge-python", type=Path, help="Python with virtuoso-bridge (default: this Python)")
    parser.add_argument("--vdraw", help="the vdraw command (default: $VDRAW or vdraw on PATH)")
    parser.add_argument("--port", type=int, default=8790, help="browser editor port")
    args = parser.parse_args()

    p = plan(args.config, args)
    target = p["out"] / "vdraw.toml"
    if target.exists():
        raise SystemExit(f"{target} already exists; it is not overwritten")
    vdraw = args.vdraw or os.environ.get("VDRAW") or shutil.which("vdraw")
    if not vdraw:
        raise SystemExit("vdraw not found: install Virtuoso Draw, put its bin/ on PATH, or pass --vdraw")
    run = subprocess.run([vdraw, *p["init"]], capture_output=True, text=True)
    if run.returncode or not target.is_file():
        raise SystemExit(f"vdraw init failed:\n{run.stdout}\n{run.stderr}")
    text = target.read_text(encoding="utf-8")
    if p["evidence"]:  # build output on the run root, as Codify keeps raw runs
        text = text.replace('evidence = "evidence"', f'evidence = {_toml_string(str(p["evidence"]))}', 1)
    target.write_text(text + extra_tables(p, args.config), encoding="utf-8")
    print(json.dumps({"vdraw_project": str(p["out"]), "build_output": str(p["evidence"] or p["out"] / "evidence"),
                      "library": p["values"]["library"],
                      "profile": p["values"]["profile"], "model_files": p["models"], "variables": p["variables"],
                      "next": ["vdraw setup   (in the project folder; live session: export the mapped symbols)",
                               "vdraw devices (check the device map)"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
