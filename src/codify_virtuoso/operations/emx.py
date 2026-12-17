"""EMX: the layout menu in the live session, a pin-aware GDS of one layout view, and one extraction run."""

from __future__ import annotations

from datetime import UTC, datetime
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess

from ..cadence.emx import load_emx_interface, required_files
from ..cadence.emx_run import check_input, execute_emx, memory_watchdog
from ..session import connect_verified
from ..workspace.project import Workspace
from . import OperationFailed, write_json
from .signoff import default_cds_lib


def plan_load(ws: Workspace) -> dict[str, object]:
    if ws.config.emx is None:
        raise ValueError(f"project config has no [emx] section: {ws.config_path}")
    output = ws.layout["emx_interface_evidence"].format(workspace_root=ws.root, utc=ws.utc())
    return {"output": str(Workspace.fresh(ws.root / output)),
            "required_files": {name: str(path) for name, path in required_files(ws.config.emx).items()},
            "steps": ["connect_verified", "load_emx_interface"]}


def load(ws: Workspace) -> dict[str, object]:
    """Load the menu, point it at the configured process file, and keep what Virtuoso now holds as evidence."""
    output = Path(plan_load(ws)["output"])
    session = connect_verified(ws.config)
    record = {
        "schema_version": "0.1",
        "captured_at_utc": datetime.now(UTC).isoformat(),
        "emx": load_emx_interface(session.client, ws.config.emx),
        "bridge": session.evidence,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    write_json(output, record)
    return {"status": "loaded", "evidence": str(output), "emx": record["emx"]}


# ---- pin-aware GDS of one layout view (EMX input) ------------------------------------------------


def require_stream_files(ws: Workspace):
    """[emx] strmout, layermap and objectmap, filled and present."""
    emx = ws.config.emx
    missing = [name for name in ("strmout", "layermap", "objectmap") if emx is None or getattr(emx, name) is None]
    if missing:
        raise ValueError(f"fill [emx] {', '.join(missing)} in {ws.config_path}")
    for name in ("strmout", "layermap", "objectmap"):
        if not getattr(emx, name).is_file():
            raise FileNotFoundError(f"emx.{name} does not exist: {getattr(emx, name)}")
    return emx


def plan_gds(ws: Workspace, cell: str, *, layout_view: str, hier_depth: int = 32,
             run_dir: Path | None = None) -> dict[str, object]:
    """strmout with -pinAttNum 1 and the PDK object map: the pin properties EMX --cadence-pins=1 needs."""
    emx = require_stream_files(ws)
    cell, layout_view = ws.name(cell), ws.view(layout_view)
    out = Workspace.fresh(run_dir or ws.path("emx_gds_dir", cell=cell, layout_view=layout_view, utc=ws.utc(),
                                             run_root=ws.config.run_root, workspace_root=ws.root))
    gds = out / f"{cell}.gds"
    cds_lib = default_cds_lib(ws)
    command = [str(emx.strmout), "-library", ws.config.library.name, "-topCell", cell, "-view", layout_view,
               "-strmFile", str(gds), "-layerMap", str(emx.layermap), "-objectMap", str(emx.objectmap),
               "-cdslib", str(cds_lib), "-pinAttNum", "1", "-hierDepth", str(hier_depth),
               "-logFile", str(out / "strmout.log")]
    return {"cell": cell, "layout_view": layout_view, "run_dir": str(out), "gds": str(gds), "command": command,
            "pdk_runtime_csh": str(ws.config.spectre.pdk_runtime_csh), "cshrc_env": ws.config.spectre.cadence_cshrc_env}


def cadence_cshrc(ws: Workspace) -> Path:
    """The Cadence C-shell setup the Bridge env file names (the variable [spectre] cadence_cshrc_env)."""
    from virtuoso_bridge.env import load_vb_env

    load_vb_env(ws.config.bridge.env_file)
    value = os.environ.get(ws.config.spectre.cadence_cshrc_env)
    if not value or not Path(value).is_file():
        raise FileNotFoundError(f"Cadence C-shell setup ${ws.config.spectre.cadence_cshrc_env} is unset or missing: {value!r}")
    return Path(value)


def gds(ws: Workspace, cell: str, **options) -> dict[str, object]:
    plan = plan_gds(ws, cell, **options)
    cshrc = str(cadence_cshrc(ws))
    out, gds_path = Path(plan["run_dir"]), Path(plan["gds"])
    out.mkdir(parents=True)
    shell = f"source {shlex.quote(cshrc)}; source {shlex.quote(plan['pdk_runtime_csh'])}; exec {shlex.join(plan['command'])}"
    done = subprocess.run(["/bin/csh", "-c", shell], capture_output=True, text=True, cwd=out)
    (out / "strmout.console.log").write_text(done.stdout + done.stderr)
    record = {"schema_version": "0.1", "kind": "emx_gds", "captured_at_utc": datetime.now(UTC).isoformat(),
              "oa": {"library": ws.config.library.name, "cell": plan["cell"], "layout_view": plan["layout_view"]},
              "command": plan["command"], "cshrc": cshrc, "pdk_runtime_csh": plan["pdk_runtime_csh"],
              "returncode": done.returncode, "gds": str(gds_path),
              "gds_sha256": _sha256(gds_path) if gds_path.is_file() else None}
    record["status"] = "exported" if done.returncode == 0 and record["gds_sha256"] else "failed"
    write_json(out / "gds_export.json", record)
    if record["status"] == "failed":
        raise OperationFailed({"status": "failed", "stage": "command", "run_dir": str(out),
                               "error": f"strmout exit {done.returncode}; see {out / 'strmout.log'}"})
    return {"status": "exported", "gds": str(gds_path), "gds_sha256": record["gds_sha256"], "gds_cell": plan["cell"],
            "run_dir": str(out), "evidence": str(out / "gds_export.json")}


# ---- one EMX extraction from an explicit codify-emx-run/1 input ---------------------------------


def plan_run(input_path: Path, *, replace: bool = False) -> dict[str, object]:
    input_path = input_path.expanduser().resolve()
    spec = json.loads(input_path.read_text())
    watchdog = memory_watchdog()
    command = check_input(spec, soft_limit_mib=watchdog["soft_limit_mib"])
    raw = Path(spec["raw_run"])
    if raw.exists() and not replace:
        raise FileExistsError(f"raw run exists (pass --replace to keep it as superseded/failed and rerun): {raw}")
    return {"input": str(input_path), "input_sha256": _sha256(input_path), "raw_run": str(raw),
            "gds_file": spec["gds_file"], "gds_sha256": spec["gds_sha256"], "ports": len(spec["ports"]),
            "replaces": str(raw) if raw.exists() else None, "command": command, "memory_watchdog": watchdog}


def run(input_path: Path, *, replace: bool = False) -> dict[str, object]:
    plan = plan_run(input_path, replace=replace)
    raw = Path(plan["raw_run"])
    kept = None
    if raw.exists():
        earlier = raw / "manifest.json"
        label = "superseded" if earlier.is_file() and json.loads(earlier.read_text()).get("status") == "completed" else "failed"
        kept = Workspace.fresh(raw.with_name(f"{raw.name}-{label}-{Workspace.utc()}"))
        raw.rename(kept)
    manifest = execute_emx(Path(plan["input"]))
    return {"status": manifest["status"], "raw_run": str(raw), "manifest": str(raw / "manifest.json"),
            "touchstone": sorted(manifest.get("outputs", [])), "returncode": manifest.get("returncode"),
            "earlier_run": str(kept) if kept else None, "memory_watchdog": manifest.get("memory_watchdog")}


def _sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()
