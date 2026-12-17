"""Create one design workspace: config/project.toml (the one workspace descriptor) and designs/.

`init` fills the workspace identity (library, Bridge env and profile, OA root, run roots) and leaves the
PDK-specific values blank for the user: technology library, Spectre runtime/models/BEOL stack, PSF
converter, EMX. `codify workspace check` lists the blanks; other commands refuse until they are filled.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil

from ..config import PDK_FIELDS
from ..workspace.project import CONFIG_RELATIVE


DESIGN_ROOT = "designs"
EVIDENCE_ROOT = "evidence"
PRIVATE_ENV = Path("private") / "bridge.env"


def _q(value: object) -> str:
    """A TOML basic string (JSON string escaping is valid TOML)."""
    return json.dumps(str(value))


def render_project_toml(*, env_file: Path, library: str, profile: str, oa_root: Path, run_root: Path,
                        raw_run_root: Path, maestro_results_root: Path | None) -> str:
    maestro = (f"[maestro]\n# Where Virtuoso writes Maestro histories: <results_root>/<library>/<cell>/<view>/results/maestro/<history>\n"
               f"results_root = {_q(maestro_results_root)}\n"
               f"# PDK/site: the Cadence `psf` converter used for PSF-ASCII copies of histories (absolute path).\n"
               f"psf_bin = \"\"\n"
               if maestro_results_root else
               "# [maestro]\n# results_root = \"/absolute/path/to/simulation\"   # where Virtuoso writes Maestro histories\n"
               "# psf_bin = \"/absolute/path/to/psf\"                 # PDK/site: Cadence PSF converter\n")
    return f"""# Codify workspace configuration (written by `codify workspace init`).
# Fill every blank "" value marked PDK, then run `codify workspace check`.

[workspace]
root = ".."

[bridge]
env_file = {_q(env_file)}
require_live_window = true
probe_skill = "1+2"
probe_expected_output = "3"

[technology]
# PDK: the logical and the installed technology library names.
logical_library = ""
installed_library = ""

[reader]
default_view = "schematic"
evidence_root = "{EVIDENCE_ROOT}"

[renderer]
raw_run_root = {_q(raw_run_root)}

[runs]
root = {_q(run_root)}
local_registry_root = "run-registry"

[inventory]
library_inventory = "{EVIDENCE_ROOT}/library-inventory.json"

[design]
root = "{DESIGN_ROOT}"

[library]
name = {_q(library)}
profile = {_q(profile)}
oa_root = {_q(oa_root)}

{maestro}
[spectre]
# PDK: the environment variable naming the Cadence C-shell setup (exported by the Bridge env file),
# the PDK runtime fragment (workspace-relative, e.g. config/<pdk>_spectre_runtime.csh),
# the absolute Spectre model root, and the BEOL stack token.
cadence_cshrc_env = ""
pdk_runtime_csh = ""
model_root = ""
beol_stack = ""

[signoff]
# PDK: the Calibre View cellmap (`codify pex run`, `codify signoff calibre-view`).
calibre_cellmap = ""

# PDK, optional: Cadence EMX, its process file, and the pin-aware GDS export (`codify emx gds`).
# [emx]
# home = "/absolute/path/to/EMX"
# process_path = "/absolute/path/to/process/dir"
# process_name = "<name>.proc"
# user_parameters = ""
# load_on_connect = false
# strmout = "/absolute/path/to/dfII/bin/strmout"
# layermap = "/absolute/path/to/<tech>.layermap"
# objectmap = "/absolute/path/to/<tech>.objectmap"
"""


def plan_init(root: Path, *, library: str, profile: str, oa_root: Path, run_root: Path,
              bridge_env: Path | None = None, bridge_env_source: Path | None = None,
              raw_run_root: Path | None = None, maestro_results_root: Path | None = None) -> dict[str, object]:
    root = root.expanduser().resolve()
    config_path = root / CONFIG_RELATIVE
    if config_path.exists():
        raise FileExistsError(f"refusing to overwrite workspace configuration: {config_path}")
    if (bridge_env is None) == (bridge_env_source is None):
        raise ValueError("give exactly one of --bridge-env (use it) or --bridge-env-source (copy it to private/bridge.env)")
    for label, value in (("library", library), ("profile", profile)):
        if not value or not value.strip():
            raise ValueError(f"{label} must not be empty")
    paths = {"oa_root": oa_root, "run_root": run_root}
    if raw_run_root is not None:
        paths["raw_run_root"] = raw_run_root
    if maestro_results_root is not None:
        paths["maestro_results_root"] = maestro_results_root
    for label, path in paths.items():
        if not Path(path).is_absolute():
            raise ValueError(f"{label} must be absolute: {path}")
    if not oa_root.is_dir():
        raise FileNotFoundError(f"OA library root does not exist: {oa_root}")
    if bridge_env_source is not None:
        if not bridge_env_source.is_file():
            raise FileNotFoundError(f"Bridge env source does not exist: {bridge_env_source}")
        env_file = root / PRIVATE_ENV
        if env_file.exists():
            raise FileExistsError(f"refusing to overwrite private Bridge env: {env_file}")
    else:
        env_file = bridge_env.expanduser().resolve()
        if not env_file.is_file():
            raise FileNotFoundError(f"Bridge env does not exist: {env_file}")
    raw = raw_run_root or run_root / "raw"
    return {
        "root": str(root), "config": str(config_path), "design_root": str(root / DESIGN_ROOT),
        "bridge_env": str(env_file), "bridge_env_copied_from": str(bridge_env_source) if bridge_env_source else None,
        "text": render_project_toml(env_file=env_file, library=library, profile=profile, oa_root=oa_root,
                                    run_root=run_root, raw_run_root=raw, maestro_results_root=maestro_results_root),
        "pdk_blank": [f"{section}.{key}" for section, key in PDK_FIELDS]
                     + (["maestro.psf_bin"] if maestro_results_root else []) + ["signoff.calibre_cellmap"],
    }


def init(root: Path, **kwargs) -> dict[str, object]:
    plan = plan_init(root, **kwargs)
    root = Path(plan["root"])
    if plan["bridge_env_copied_from"]:
        env_file = Path(plan["bridge_env"])
        env_file.parent.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(env_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "wb") as handle, open(plan["bridge_env_copied_from"], "rb") as source:
            shutil.copyfileobj(source, handle)   # copied, never printed
    config_path = Path(plan["config"])
    config_path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(config_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(plan["text"])
    for folder in (DESIGN_ROOT, EVIDENCE_ROOT):
        (root / folder).mkdir(exist_ok=True)
    result = {key: value for key, value in plan.items() if key != "text"}
    return {"status": "initialized", **result,
            "next": "fill the blank PDK fields in config/project.toml, then run `codify workspace check`"}
