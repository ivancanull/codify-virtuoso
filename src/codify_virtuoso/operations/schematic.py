"""Saved-schematic operations: offline manifest validation, render (L2), readbacks, image capture.

The single steps take a ProjectConfig and explicit paths, so task Python can call them with its own
evidence locations. The chains (`create`, `read_schematic_of`, `read_netlist_of`, `capture_image`)
take a Workspace, which names every path.
"""

from __future__ import annotations

from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import re
from typing import Any

from ..cadence.render import (
    elaborate_structural_manifest,
    read_saved_schematic,
    render,
    validate_manifest,
    validate_structural_manifest,
)
from ..cadence.schematic_image import capture_schematic_image
from ..cadence.schematic_readback import build_netlist_readback_manifest, build_readback_manifest
from ..config import ProjectConfig
from ..session import connect_verified
from ..workspace.project import Workspace
from . import OperationFailed, error_record, write_json
from .maestro import delete_saved_view


_BINDING = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=-?[0-9]+")


# ---- offline -----------------------------------------------------------------------------------


def parse_bindings(bindings: list[str] | None) -> dict[str, int]:
    """NAME=INTEGER structural-parameter bindings, each name once."""
    values: dict[str, int] = {}
    for binding in bindings or []:
        if not _BINDING.fullmatch(binding):
            raise ValueError(f"--structural-parameter must be NAME=INTEGER: {binding!r}")
        name, _, raw = binding.partition("=")
        if name in values:
            raise ValueError(f"duplicate structural parameter binding: {name}")
        values[name] = int(raw)
    return values


def validate_render_manifest(source: dict[str, Any], structural_values: dict[str, int] | None = None,
                             expected: dict[str, str] | None = None) -> tuple[dict[str, Any] | None, dict[str, object]]:
    """The renderer's offline dry run: (elaborated manifest or None for an unbound template, summary)."""
    structural_values = structural_values or {}
    has_template = bool(source.get("structural_parameters"))
    if has_template and not structural_values:
        validate_structural_manifest(source)
        _check_target(source, expected)
        return None, {"status": "validated_template_dry_run",
                      "target": [source["library"], source["cell"], source["view"]],
                      "required_structural_parameters": source["structural_parameters"]}
    if structural_values and not has_template:
        raise ValueError("--structural-parameter requires a manifest with structural_parameters")
    manifest = elaborate_structural_manifest(source, structural_values) if has_template else source
    validate_manifest(manifest)
    _check_target(manifest, expected)
    return manifest, {"status": "validated_dry_run", "target": [manifest["library"], manifest["cell"], manifest["view"]],
                      "structural_parameter_values": structural_values}


# ---- single steps ------------------------------------------------------------------------------


def render_manifest(config: ProjectConfig, manifest_path: Path, *, evidence_dir: Path,
                    structural_values: dict[str, int] | None = None, expected: dict[str, str] | None = None,
                    overwrite: bool = False) -> dict[str, object]:
    """L2: render one placed manifest into OA and verify it. `overwrite` is the renderer's raw in-place
    delete; the `create` chain never uses it (it deletes with its own versioned evidence instead)."""
    structural_values = structural_values or {}
    source = json.loads(manifest_path.read_text())
    manifest, _ = validate_render_manifest(source, structural_values, expected)
    if manifest is None:
        raise ValueError("rendering requires all declared --structural-parameter bindings")
    has_template = bool(source.get("structural_parameters"))
    evidence_dir.mkdir(parents=True, exist_ok=False)
    input_snapshot = evidence_dir / "input.json"
    input_snapshot.write_text(json.dumps(source, indent=2, sort_keys=True) + "\n")
    elaborated_snapshot = None
    if has_template:
        elaborated_snapshot = evidence_dir / "elaborated_input.json"
        elaborated_snapshot.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    record: dict[str, object] = {
        "status": "running",
        "stage": "connect_verified",
        "input_manifest": str(manifest_path.resolve()),
        "input_manifest_sha256": _sha256(manifest_path),
        "input_snapshot": str(input_snapshot),
        "input_snapshot_sha256": _sha256(input_snapshot),
        "elaborated_input_snapshot": str(elaborated_snapshot) if elaborated_snapshot else None,
        "elaborated_input_snapshot_sha256": _sha256(elaborated_snapshot) if elaborated_snapshot else None,
        "structural_parameter_values": structural_values,
        "target": {"library": manifest["library"], "cell": manifest["cell"], "view": manifest["view"]},
    }
    record_path = evidence_dir / "manifest.json"
    write_json(record_path, record)
    try:
        session = connect_verified(config)
        record["bridge"] = session.evidence
        result = render(session.client, manifest, evidence_dir, allowed_oa_root=config.library.oa_root,
                        expected_technology_library=config.logical_technology_library, overwrite=overwrite,
                        progress=record)
        record.update(result)
        write_json(record_path, record)
    except Exception as error:
        record["status"] = "failed"
        record["error"] = error_record(error)
        write_json(record_path, record)
        raise OperationFailed({"status": "failed", "stage": record["stage"], "evidence": str(evidence_dir),
                               "error": str(error)}) from error
    return {"status": result["status"], "evidence": str(evidence_dir)}


def read_schematic(config: ProjectConfig, *, library: str, cell: str, view: str, output: Path,
                   session=None) -> dict[str, object]:
    """L2: one saved OA schematic into an immutable semantic readback (read-only on OA)."""
    if output.exists():
        raise FileExistsError(f"refusing to overwrite evidence: {output}")
    session = session or connect_verified(config)
    saved = read_saved_schematic(session.client, library, cell, view)
    record = build_readback_manifest(saved, bridge=session.evidence)
    output.parent.mkdir(parents=True, exist_ok=True)
    write_json(output, record)
    return {"status": "l2_schematic_readback_complete", "evidence": str(output),
            "saved_schematic_sha256": record["saved_schematic_sha256"],
            "netlist_contract": record["contracts"]["netlist"]["status"],
            "schematic_contract": record["contracts"]["schematic"]["status"]}


def read_netlist(config: ProjectConfig, *, library: str, cell: str, view: str, output: Path,
                 session=None) -> dict[str, object]:
    """One saved OA schematic into a compact netlist-oriented readback (read-only on OA)."""
    if output.exists():
        raise FileExistsError(f"refusing to overwrite evidence: {output}")
    session = session or connect_verified(config)
    saved = read_saved_schematic(session.client, library, cell, view)
    record = build_netlist_readback_manifest(saved)
    output.parent.mkdir(parents=True, exist_ok=True)
    write_json(output, record)
    return {"status": "netlist_readback_complete", "evidence": str(output)}


def capture_image_to(config: ProjectConfig, *, library: str, cell: str, view: str, image: Path,
                     keep_open: bool = False) -> dict[str, object]:
    """Screenshot one saved schematic in a temporary read-only window; a JSON sidecar records it."""
    if image.exists():
        raise FileExistsError(f"refusing to overwrite {image}")
    image.parent.mkdir(parents=True, exist_ok=True)
    session = connect_verified(config, library_name=library)
    record = capture_schematic_image(session.client, library, cell, view, image.resolve(), keep_open=keep_open)
    evidence = image.with_suffix(".json")
    evidence.write_text(json.dumps({"kind": "schematic_image_capture", "captured_at_utc": datetime.now(UTC).isoformat(),
                                    "target": {"library": library, "cell": cell, "view": view},
                                    "bridge": session.evidence, **record}, indent=2) + "\n", encoding="utf-8")
    return {"status": "complete", **record}


# ---- chains on a workspace ---------------------------------------------------------------------


def readback_path(ws: Workspace, kind: str, cell: str, view: str | None = None) -> Path:
    """designs/CELL/schematic-readback.json (<VIEW>-readback.json), or [<VIEW>-]netlist-readback.json."""
    key = {"schematic": "schematic_readback", "netlist": "netlist_readback"}[kind]
    return ws.path(key, cell=cell, view=view, kind="schematic")


def read_schematic_of(ws: Workspace, cell: str, view: str | None = None, *, session=None) -> dict[str, object]:
    view = ws.view(view or "schematic")
    output = Workspace.fresh(readback_path(ws, "schematic", cell, view))
    return {**read_schematic(ws.config, library=ws.config.library.name, cell=cell, view=view, output=output,
                             session=session), "cell": cell, "view": view}


def read_netlist_of(ws: Workspace, cell: str, view: str | None = None, *, session=None) -> dict[str, object]:
    view = ws.view(view or "schematic")
    output = Workspace.fresh(readback_path(ws, "netlist", cell, view))
    return {**read_netlist(ws.config, library=ws.config.library.name, cell=cell, view=view, output=output,
                           session=session), "cell": cell, "view": view}


def plan_create(ws: Workspace, cell: str, manifest_file: str | None = None, *,
                bindings: list[str] | None = None, overwrite: bool = False) -> dict[str, object]:
    """Everything `create` would do, after the renderer's offline dry run against CELL and the manifest view."""
    manifest_path = ws.design_file(cell, manifest_file, default_key="schematic_manifest")
    source = json.loads(manifest_path.read_text())
    view = ws.view(str(source.get("view")))
    values = parse_bindings(bindings)
    if source.get("structural_parameters") and not values:
        raise ValueError("structural template requires at least one --structural-parameter NAME=INTEGER binding")
    expected = {"library": ws.config.library.name, "cell": cell, "view": view}
    _, validation = validate_render_manifest(source, values, expected)
    stem = manifest_path.stem
    plan: dict[str, object] = {"cell": cell, "view": view, "manifest": str(manifest_path), "overwrite": overwrite,
                               "structural_parameter_values": values, "validation": validation}
    if not overwrite:
        plan["evidence"] = str(Workspace.fresh(ws.path("schematic_create_evidence", cell=cell, stem=stem)))
        plan["steps"] = ["render"]
        return plan
    sha16 = _sha256(manifest_path)[:16]
    attempt = 1
    while (root := ws.path("schematic_overwrite_evidence", cell=cell, stem=stem, manifest_sha16=sha16,
                           attempt=attempt)).exists() or root.is_symlink():
        attempt += 1
    plan["evidence"] = str(root)
    plan["steps"] = ["pre_schematic_readback", "pre_netlist_readback", "delete_view", "render",
                     "post_schematic_readback", "post_netlist_readback"]
    return plan


def create(ws: Workspace, cell: str, manifest_file: str | None = None, *, bindings: list[str] | None = None,
           overwrite: bool = False) -> dict[str, object]:
    """Render the manifest's view; with overwrite, read back, delete, render and read back again."""
    plan = plan_create(ws, cell, manifest_file, bindings=bindings, overwrite=overwrite)
    manifest_path, view, evidence = Path(plan["manifest"]), plan["view"], Path(plan["evidence"])
    values = plan["structural_parameter_values"]
    expected = {"library": ws.config.library.name, "cell": cell, "view": view}
    if not overwrite:
        result = render_manifest(ws.config, manifest_path, evidence_dir=evidence, structural_values=values,
                                 expected=expected)
        return {**result, "cell": cell, "view": view}
    evidence.mkdir(parents=True)
    library = ws.config.library.name
    steps: dict[str, object] = {}
    actions = (
        ("pre_schematic_readback", lambda: read_schematic(ws.config, library=library, cell=cell, view=view,
                                                          output=evidence / "pre-schematic-readback.json")),
        ("pre_netlist_readback", lambda: read_netlist(ws.config, library=library, cell=cell, view=view,
                                                      output=evidence / "pre-netlist-readback.json")),
        ("delete_view", lambda: delete_saved_view(ws.config, library=library, cell=cell, view=view,
                                                  evidence_dir=evidence / "delete")),
        ("render", lambda: render_manifest(ws.config, manifest_path, evidence_dir=evidence / "render",
                                           structural_values=values, expected=expected)),
        ("post_schematic_readback", lambda: read_schematic(ws.config, library=library, cell=cell, view=view,
                                                           output=evidence / "post-schematic-readback.json")),
        ("post_netlist_readback", lambda: read_netlist(ws.config, library=library, cell=cell, view=view,
                                                       output=evidence / "post-netlist-readback.json")),
    )
    for stage, action in actions:
        try:
            steps[stage] = action()
        except OperationFailed as failure:
            raise OperationFailed({**failure.summary, "stage": stage, "cell": cell, "evidence": str(evidence),
                                   "step_evidence": failure.summary.get("evidence"), "steps": steps}) from failure
        except Exception as error:
            raise OperationFailed({"status": "failed", "stage": stage, "cell": cell, "evidence": str(evidence),
                                   "error": f"{type(error).__name__}: {error}", "steps": steps}) from error
    return {"status": "schematic_overwrite_completed", "cell": cell, "view": view, "evidence": str(evidence),
            "steps": steps}


def plan_image(ws: Workspace, cell: str, view: str | None = None, output: Path | None = None) -> dict[str, object]:
    view = ws.view(view or "schematic")
    image = output if output is not None else ws.path("schematic_image", cell=cell, view=view, kind="schematic",
                                                     utc=ws.utc())
    image = Path(image).expanduser().resolve()
    if image.exists():
        raise FileExistsError(f"refusing to overwrite {image}")
    return {"cell": cell, "view": view, "image": str(image), "record": str(image.with_suffix(".json"))}


def capture_image(ws: Workspace, cell: str, view: str | None = None, output: Path | None = None, *,
                  keep_open: bool = False) -> dict[str, object]:
    plan = plan_image(ws, cell, view, output)
    result = capture_image_to(ws.config, library=ws.config.library.name, cell=cell, view=plan["view"],
                              image=Path(plan["image"]), keep_open=keep_open)
    return {**result, "cell": cell, "view": plan["view"], "record": plan["record"]}


# ---- helpers -----------------------------------------------------------------------------------


def _check_target(manifest: dict[str, Any], expected: dict[str, str] | None) -> None:
    for field, value in (expected or {}).items():
        if manifest[field] != value:
            raise ValueError(f"manifest target {field} must be {value!r}, observed {manifest[field]!r}")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
