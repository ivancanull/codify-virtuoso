"""Project-owned configuration that references, but never copies, Bridge secrets."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import tomllib


@dataclass(frozen=True)
class BridgeConfig:
    env_file: Path
    require_live_window: bool
    probe_skill: str
    probe_expected_output: str


@dataclass(frozen=True)
class LibraryConfig:
    """The single Cadence design library and its local ownership facts."""

    name: str
    profile: str
    oa_root: Path


@dataclass(frozen=True)
class SpectreConfig:
    """Standalone Spectre environment facts supplied by the design project."""

    cadence_cshrc_env: str
    pdk_runtime_csh: Path
    model_root: Path
    beol_stack: str


@dataclass(frozen=True)
class EmxConfig:
    """Cadence EMX install and the PDK process file its Virtuoso menu should use."""

    home: Path
    process_path: Path
    process_name: str
    load_on_connect: bool
    user_parameters: str = ""
    # Pin-aware GDS export for EMX (`codify emx gds`): the Cadence strmout and the PDK layer/object maps.
    strmout: Path | None = None
    layermap: Path | None = None
    objectmap: Path | None = None


@dataclass(frozen=True)
class SignoffConfig:
    """PDK files the Calibre flows need beyond a signoff manifest."""

    calibre_cellmap: Path | None = None


@dataclass(frozen=True)
class MaestroConfig:
    """Where Virtuoso writes Maestro histories, and the PSF converter used to copy them."""

    results_root: Path
    psf_bin: Path | None = None


@dataclass(frozen=True)
class AskConfig:
    """Ask Claude layout-window button: its folder (inbox/ + attached session), and its key."""

    root: Path
    bind_key: str = "<Key>F9"
    load_on_connect: bool = False


@dataclass(frozen=True)
class ProjectConfig:
    workspace_root: Path
    bridge: BridgeConfig
    logical_technology_library: str
    installed_technology_library: str
    default_view: str
    evidence_root: Path
    raw_run_root: Path
    run_root: Path
    inventory_path: Path
    local_run_registry_root: Path
    design_root: Path
    library: LibraryConfig
    spectre: SpectreConfig
    emx: EmxConfig | None = None
    ask: AskConfig | None = None
    maestro: MaestroConfig | None = None
    signoff: SignoffConfig = field(default_factory=SignoffConfig)
    # Optional [layout] overrides of the Workspace path patterns; empty means the Codify defaults.
    layout: dict[str, str] = field(default_factory=dict)


# The PDK-specific values `codify workspace init` leaves blank for the user to fill.
PDK_FIELDS = (
    ("technology", "logical_library"),
    ("technology", "installed_library"),
    ("spectre", "cadence_cshrc_env"),
    ("spectre", "pdk_runtime_csh"),
    ("spectre", "model_root"),
    ("spectre", "beol_stack"),
)


class PdkFieldsBlank(ValueError):
    """project.toml still has blank PDK fields; nothing that needs the PDK can run."""

    def __init__(self, path: Path, fields: list[str]) -> None:
        super().__init__(f"{path}: fill the blank PDK fields: {', '.join(fields)}")
        self.fields = fields


def blank_pdk_fields(raw: dict[str, object]) -> list[str]:
    blank = []
    for section, key in PDK_FIELDS:
        value = raw.get(section, {}).get(key) if isinstance(raw.get(section), dict) else None
        if not isinstance(value, str) or not value.strip():
            blank.append(f"{section}.{key}")
    return blank


@dataclass(frozen=True)
class WorkspaceIdentity:
    """The non-PDK facts: enough to probe Bridge before the PDK fields are filled."""

    env_file: Path
    profile: str
    library: str
    oa_root: Path
    require_live_window: bool
    probe_skill: str
    probe_expected_output: str


def load_workspace_identity(path: Path) -> WorkspaceIdentity:
    with path.resolve().open("rb") as handle:
        raw = tomllib.load(handle)
    library = _load_library(raw["library"])
    bridge = raw["bridge"]
    env_file = Path(bridge["env_file"])
    if not env_file.is_absolute():
        raise ValueError("bridge.env_file must be absolute")
    return WorkspaceIdentity(env_file=env_file, profile=library.profile, library=library.name,
                             oa_root=library.oa_root, require_live_window=bool(bridge["require_live_window"]),
                             probe_skill=str(bridge["probe_skill"]),
                             probe_expected_output=str(bridge["probe_expected_output"]))


def load_project_config(path: Path) -> ProjectConfig:
    """Load the small project contract and fail early on missing required keys."""
    config_path = path.resolve()
    with config_path.open("rb") as handle:
        raw = tomllib.load(handle)
    blank = blank_pdk_fields(raw)
    if blank:
        raise PdkFieldsBlank(config_path, blank)
    workspace = raw["workspace"]
    bridge = raw["bridge"]
    technology = raw["technology"]
    reader = raw["reader"]
    renderer = raw["renderer"]
    runs = raw["runs"]
    inventory = raw["inventory"]
    design = raw["design"]
    library = raw["library"]
    spectre = raw["spectre"]
    env_file = Path(bridge["env_file"])
    if not env_file.is_absolute():
        raise ValueError("bridge.env_file must be absolute")
    library_config = _load_library(library)
    workspace_root = _resolve_path(config_path.parent, workspace["root"])
    return ProjectConfig(
        workspace_root=workspace_root,
        bridge=BridgeConfig(
            env_file=env_file,
            require_live_window=bool(bridge["require_live_window"]),
            probe_skill=str(bridge["probe_skill"]),
            probe_expected_output=str(bridge["probe_expected_output"]),
        ),
        logical_technology_library=str(technology["logical_library"]),
        installed_technology_library=str(technology["installed_library"]),
        default_view=str(reader["default_view"]),
        evidence_root=_resolve_path(workspace_root, reader["evidence_root"]),
        raw_run_root=_resolve_path(workspace_root, renderer["raw_run_root"]),
        run_root=_resolve_path(workspace_root, runs["root"]),
        inventory_path=_resolve_path(workspace_root, inventory["library_inventory"]),
        local_run_registry_root=_resolve_path(workspace_root, runs["local_registry_root"]),
        design_root=_resolve_path(workspace_root, design["root"]),
        library=library_config,
        spectre=_load_spectre(spectre, workspace_root),
        emx=_load_emx(raw["emx"]) if "emx" in raw else None,
        ask=_load_ask(raw["ask"]) if "ask" in raw else None,
        maestro=_load_maestro(raw["maestro"]) if "maestro" in raw else None,
        signoff=_load_signoff(raw.get("signoff", {})),
        layout=_load_layout(raw.get("layout", {})),
    )


def _resolve_path(root: Path, value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else (root / path).resolve()


def _load_library(raw: dict[str, object]) -> LibraryConfig:
    name = raw.get("name")
    profile = raw.get("profile")
    oa_root = raw.get("oa_root")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("library.name must not be empty")
    if not isinstance(profile, str) or not profile.strip():
        raise ValueError("library.profile must not be empty")
    if not isinstance(oa_root, str) or not oa_root.strip():
        raise ValueError("library.oa_root must not be empty")
    path = Path(oa_root)
    if not path.is_absolute():
        raise ValueError("library.oa_root must be absolute")
    return LibraryConfig(name=name, profile=profile, oa_root=path)


def _load_spectre(raw: dict[str, object], workspace_root: Path) -> SpectreConfig:
    cshrc_env = raw.get("cadence_cshrc_env")
    runtime_csh = raw.get("pdk_runtime_csh")
    model_root = raw.get("model_root")
    beol_stack = raw.get("beol_stack")
    if not isinstance(cshrc_env, str) or not cshrc_env.strip():
        raise ValueError("spectre.cadence_cshrc_env must not be empty")
    if not isinstance(runtime_csh, str) or not runtime_csh.strip():
        raise ValueError("spectre.pdk_runtime_csh must not be empty")
    if not isinstance(model_root, str) or not model_root.strip():
        raise ValueError("spectre.model_root must not be empty")
    path = Path(model_root)
    if not path.is_absolute():
        raise ValueError("spectre.model_root must be absolute")
    if not isinstance(beol_stack, str) or not beol_stack.strip() or any(char.isspace() for char in beol_stack):
        raise ValueError("spectre.beol_stack must be one non-empty shell token")
    return SpectreConfig(
        cadence_cshrc_env=cshrc_env,
        pdk_runtime_csh=_resolve_path(workspace_root, runtime_csh),
        model_root=path,
        beol_stack=beol_stack,
    )


def _load_ask(raw: dict[str, object]) -> AskConfig:
    root = raw.get("root")
    bind_key = raw.get("bind_key", "<Key>F9")
    load_on_connect = raw.get("load_on_connect", False)
    if not isinstance(root, str) or not Path(root).is_absolute():
        raise ValueError("ask.root must be an absolute path")
    if not isinstance(bind_key, str) or "<Key>" not in bind_key or '"' in bind_key:
        raise ValueError('ask.bind_key must be a Virtuoso key such as "<Key>F9"')
    if not isinstance(load_on_connect, bool):
        raise ValueError("ask.load_on_connect must be true or false")
    return AskConfig(root=Path(root), bind_key=bind_key, load_on_connect=load_on_connect)


def _load_emx(raw: dict[str, object]) -> EmxConfig:
    home = raw.get("home")
    process_path = raw.get("process_path")
    process_name = raw.get("process_name")
    load_on_connect = raw.get("load_on_connect", False)
    for name, value in (("home", home), ("process_path", process_path)):
        if not isinstance(value, str) or not Path(value).is_absolute():
            raise ValueError(f"emx.{name} must be an absolute path")
    if not isinstance(process_name, str) or not process_name.endswith(".proc") or "/" in process_name:
        raise ValueError("emx.process_name must be one .proc file name inside emx.process_path")
    if not isinstance(load_on_connect, bool):
        raise ValueError("emx.load_on_connect must be true or false")
    stream = {name: _optional_path(raw.get(name), f"emx.{name}") for name in ("strmout", "layermap", "objectmap")}
    return EmxConfig(
        home=Path(home),
        process_path=Path(process_path),
        process_name=process_name,
        load_on_connect=load_on_connect,
        user_parameters=str(raw.get("user_parameters", "")),
        **stream,
    )


def _load_signoff(raw: object) -> SignoffConfig:
    if not isinstance(raw, dict):
        raise ValueError("signoff must be a table")
    return SignoffConfig(calibre_cellmap=_optional_path(raw.get("calibre_cellmap"), "signoff.calibre_cellmap"))


def _optional_path(value: object, label: str) -> Path | None:
    """An absolute path, or None when absent or blank (a PDK value still to fill)."""
    if value is None or value == "":
        return None
    if not isinstance(value, str) or not Path(value).is_absolute():
        raise ValueError(f"{label} must be an absolute path")
    return Path(value)


def _load_maestro(raw: dict[str, object]) -> MaestroConfig:
    results_root = raw.get("results_root")
    psf_bin = raw.get("psf_bin")
    if not isinstance(results_root, str) or not Path(results_root).is_absolute():
        raise ValueError("maestro.results_root must be an absolute path")
    if psf_bin == "":
        psf_bin = None   # blank in a fresh workspace: a PDK/site value still to fill
    if psf_bin is not None and (not isinstance(psf_bin, str) or not Path(psf_bin).is_absolute()):
        raise ValueError("maestro.psf_bin must be an absolute path")
    return MaestroConfig(results_root=Path(results_root), psf_bin=Path(psf_bin) if psf_bin else None)


def _load_layout(raw: object) -> dict[str, str]:
    if not isinstance(raw, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in raw.items()):
        raise ValueError("layout must be a table of string path patterns")
    return dict(raw)
