"""One design workspace: its configuration, its path rules, and its name checks.

Every command resolves names and paths here, so a project's organization lives in one place
(the Codify defaults below, optionally overridden by a `[layout]` table in `config/project.toml`).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
import hashlib
import os
from pathlib import Path
import re
from typing import Mapping

from ..config import ProjectConfig, load_project_config


CONFIG_RELATIVE = Path("config") / "project.toml"
WORKSPACE_ENV = "CODIFY_WORKSPACE"

# Today's evidence names. `{view_prefix}` is "" for the default view, else "<view>-";
# `{view_suffix}` is "" for the default view, else "-<view>".
DEFAULT_LAYOUT: dict[str, str] = {
    "design_dir": "{design_root}/{cell}",
    "evidence_dir": "{design_dir}/evidence",
    "schematic_manifest": "schematic_manifest.json",
    "maestro_manifest": "maestro_manifest.json",
    "signoff_manifest": "signoff.json",
    "schematic_readback": "{design_dir}/{view}-readback.json",
    "netlist_readback": "{design_dir}/{view_prefix}netlist-readback.json",
    "maestro_readback": "{evidence_dir}/maestro-readback-manifest{view_suffix}-{utc}.json",
    "maestro_create_evidence": "{evidence_dir}/maestro-create-{stem}",
    "maestro_overwrite_evidence": "{evidence_dir}/maestro-overwrite-{stem}-{manifest_sha16}-attempt-{attempt:03d}",
    "maestro_overwrite_run_id": "{cell}{view_suffix}-maestro-{phase}-overwrite-{manifest_sha16}-attempt-{attempt}",
    "run_id": "maestro-{cell}{view_suffix}-{action}-{utc}",
    "spectre_manifest": "spectre_manifest.json",
    "spectre_coordinates": "coordinate_examples.json",
    "spectre_campaign_run_id": "{cell}-spectre-{utc_ns}",
    "emx_interface_evidence": "{workspace_root}/evidence/emx-interface/emx-interface-{utc}.json",
    "signoff_check_manifest": "signoff_required.json",
    "signoff_run_id": "{cell}-signoff-default",
    "signoff_run_dir": "{run_root}/signoff/{run_id}",
    "signoff_check_run_dir": "{run_root}/signoff/{cell}/{layout_view}",
    "signoff_verdict": "{design_dir}/signoff/{layout_view}.json",
    "signoff_verdict_earlier": "{design_dir}/signoff/earlier/{layout_view}-{utc}-failed.json",
    "calibre_view_run_dir": "{run_root}/pex/{cell}/{view}",
    "pex_spec": "pex_required.json",
    "pex_run_dir": "{run_root}/pex/{cell}/{layout_view}",
    "pex_record": "{design_dir}/pex/{native_view}.json",
    "emx_gds_dir": "{run_root}/emx/{cell}/{layout_view}-gds-{utc}",
    "layout_data": "layout.json",
    "emx_settings": "emx.json",
    "vdraw_project": "{workspace_root}/vdraw/vdraw.toml",
    "vdraw_source": "",          # the virtuoso-draw source folder, when virtuoso_draw is not installed
    "chain_dir": "{run_root}/chain/{cell}/{commit12}",
    "chain_record": "{design_dir}/chain/{commit12}.json",
    "layout_inventory_dir": "{workspace_root}/vdraw/symbols/_layout/{set}",
    "schematic_create_evidence": "{evidence_dir}/schematic-create-{stem}",
    "schematic_overwrite_evidence": "{evidence_dir}/schematic-overwrite-{stem}-{manifest_sha16}-attempt-{attempt:03d}",
    "schematic_image": "{evidence_dir}/schematic-image{view_suffix}-{utc}.png",
    "view_delete_evidence": "{evidence_dir}/view-delete-{view}-{utc}",
    "library_refresh_evidence": "{workspace_root}/evidence/library-readback-refresh/library-readback-{utc_ns}",
    "design_archive_dir": "{design_root}/ARCHIVE/{cell}",
}

DEFAULT_VIEWS = {"schematic": "schematic", "maestro": "maestro"}

_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
_VIEW = re.compile(r"[A-Za-z0-9][A-Za-z0-9_]*")
_JSON_FILE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*\.json")


class WorkspaceNotFound(FileNotFoundError):
    """No design workspace could be resolved."""


def _config_path(path: Path) -> Path:
    path = path.expanduser().resolve()
    config_path = path if path.is_file() else path / CONFIG_RELATIVE
    if not config_path.is_file():
        raise WorkspaceNotFound(f"workspace configuration does not exist: {config_path}")
    return config_path


@dataclass(frozen=True)
class Workspace:
    root: Path
    config_path: Path
    config: ProjectConfig
    layout: Mapping[str, str]

    # ---- discovery -------------------------------------------------------------------------

    @classmethod
    def discover(
        cls,
        explicit: Path | str | None = None,
        *,
        cwd: Path | None = None,
        environ: Mapping[str, str] | None = None,
    ) -> "Workspace":
        """--workspace, then CODIFY_WORKSPACE, then the first config/project.toml above cwd."""
        return cls.at(cls.locate(explicit, cwd=cwd, environ=environ))

    @staticmethod
    def locate(
        explicit: Path | str | None = None,
        *,
        cwd: Path | None = None,
        environ: Mapping[str, str] | None = None,
    ) -> Path:
        """The config/project.toml discovery would use, without loading it."""
        environ = os.environ if environ is None else environ
        if explicit is not None:
            return _config_path(Path(explicit))
        if environ.get(WORKSPACE_ENV):
            return _config_path(Path(environ[WORKSPACE_ENV]))
        start = (cwd or Path.cwd()).resolve()
        for directory in (start, *start.parents):
            if (directory / CONFIG_RELATIVE).is_file():
                return directory / CONFIG_RELATIVE
        raise WorkspaceNotFound(
            f"no {CONFIG_RELATIVE} in {start} or above; pass --workspace, set {WORKSPACE_ENV}, "
            "or create one with `codify workspace init`"
        )

    @classmethod
    def at(cls, path: Path) -> "Workspace":
        """A workspace root directory, or its config/project.toml."""
        config_path = _config_path(path)
        config = load_project_config(config_path)
        unknown = set(config.layout) - set(DEFAULT_LAYOUT)
        if unknown:
            raise ValueError(f"unknown [layout] keys: {sorted(unknown)}")
        return cls(
            root=config.workspace_root,
            config_path=config_path,
            config=config,
            layout={**DEFAULT_LAYOUT, **config.layout},
        )

    def identity(self) -> dict[str, str]:
        """Recorded in every command's output, so the workspace is evidence, not an assumption."""
        return {
            "root": str(self.root),
            "config": str(self.config_path),
            "config_sha256": hashlib.sha256(self.config_path.read_bytes()).hexdigest(),
        }

    def session(self):
        """The one Bridge preflight: profile, CIW probe, live window."""
        from ..session import connect_verified

        return connect_verified(self.config)

    # ---- names -----------------------------------------------------------------------------

    @staticmethod
    def name(value: str, kind: str = "cell") -> str:
        """A cell, run ID or history name: one simple name, never a path."""
        if not _NAME.fullmatch(value or ""):
            raise ValueError(f"{kind} must be one simple explicit name, not a path: {value!r}")
        return value

    @staticmethod
    def view(value: str) -> str:
        if not _VIEW.fullmatch(value or ""):
            raise ValueError(f"view must be one simple view name: {value!r}")
        return value

    @staticmethod
    def json_filename(value: str) -> str:
        if not _JSON_FILE.fullmatch(value or ""):
            raise ValueError(f"manifest must be a JSON filename in the cell design directory: {value!r}")
        return value

    @staticmethod
    def utc() -> str:
        return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")

    # ---- paths -----------------------------------------------------------------------------

    def path(self, key: str, *, cell: str, view: str | None = None, kind: str = "maestro", **fields: object) -> Path:
        """Render one layout pattern for one cell."""
        return Path(self._render(key, cell=cell, view=view, kind=kind, **fields))

    def text(self, key: str, *, cell: str, view: str | None = None, kind: str = "maestro", **fields: object) -> str:
        """Render one layout pattern that names something rather than a path (a run ID)."""
        return self._render(key, cell=cell, view=view, kind=kind, **fields)

    def design_dir(self, cell: str) -> Path:
        return self.path("design_dir", cell=cell)

    def evidence_dir(self, cell: str) -> Path:
        return self.path("evidence_dir", cell=cell)

    def design_file(self, cell: str, filename: str | None, *, default_key: str, must_exist: bool = True) -> Path:
        """A manifest named by filename inside the cell's design directory, or an explicit path
        (any value containing "/", e.g. a task-owned or shared manifest), which must exist."""
        if filename and "/" in filename:
            path = Path(filename).expanduser().resolve()
            if path.suffix != ".json" or not path.is_file():
                raise FileNotFoundError(f"manifest path must be an existing .json file: {path}")
            return path
        name = self.json_filename(filename or self.layout[default_key])
        path = self.design_dir(cell) / name
        if must_exist and not path.is_file():
            raise FileNotFoundError(f"manifest does not exist: {path}")
        return path

    def run_id(self, cell: str, action: str, *, view: str | None = None, utc: str | None = None) -> str:
        return self.name(self.text("run_id", cell=cell, view=view, action=action, utc=utc or self.utc()), "run ID")

    @staticmethod
    def fresh(path: Path) -> Path:
        """Refuse to reuse existing evidence."""
        if path.exists() or path.is_symlink():
            raise FileExistsError(f"refusing to overwrite existing evidence: {path}")
        return path

    @staticmethod
    def next_attempt(first: Path, numbered) -> Path:
        """`first` if free, else numbered(2), numbered(3), ... — a failed attempt stays as evidence."""
        if not (first.exists() or first.is_symlink()):
            return first
        attempt = 2
        while (candidate := numbered(attempt)).exists() or candidate.is_symlink():
            attempt += 1
        return candidate

    # ---- internals -------------------------------------------------------------------------

    def _render(self, key: str, *, cell: str, view: str | None, kind: str, **fields: object) -> str:
        cell = self.name(cell, "cell")
        default_view = DEFAULT_VIEWS[kind]
        view = self.view(view or default_view)
        values: dict[str, object] = {
            "design_root": self.config.design_root,
            "cell": cell,
            "view": view,
            "view_prefix": "" if view == default_view else f"{view}-",
            "view_suffix": "" if view == default_view else f"-{view}",
            **fields,
        }
        values["design_dir"] = self.layout["design_dir"].format(**values)
        values["evidence_dir"] = self.layout["evidence_dir"].format(**values)
        return self.layout[key].format(**values)
