"""Generate a Calibre View from a CALIBREVIEW PEX netlist, inside Virtuoso.

This is the step after `signoff.run_signoff`: the PEX stage stops at the
netlist, and Calibre View back-annotates that netlist into an OA view through
the PDK cellmap.

It runs the way Calibre Interactive hands it to Virtuoso.
`mgc_rve_load_setup_file` takes the Calibre View settings and
`mgc_rve_run_pex` back-annotates the netlist; `fdiBA` then asks Virtuoso over
IPC to place the device pcells.  Run standalone, `fdiBA` cannot place them and
leaves every device pcell out with FDI3092, while still reporting success --
which is why this module never runs it that way.

A generated view is stamped with the cellview property `CALVIEW "TRUE"`; a
view built any other way does not carry it, and `generate_calibre_view`
requires it.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .cellview import check_and_save_cellview, read_cellview_properties, release_cellview
from .device_reader import require_identifier
from .view_delete import delete_view, view_exists_skill

CALIBRE_VIEW_MARKER = ("CALVIEW", "TRUE")

OPEN_MODES = ("don't_open", "read_mode", "edit_mode")

# Every setting Calibre View's setup file carries apart from the identities.
# The defaults are Calibre Interactive's schematic-view settings as used for
# a PDK's reference views; `open_calibreview` is the caller's choice.
DEFAULT_SETTINGS = {
    "calibreview_type": "schematic",
    "create_terminals": "all",
    "preserve_device_case": "off",
    "execute_callbacks": "off",
    "suppress_notes": "off",
    "reset_properties": "(m=1)",
    "magnify_devices_by": "1.000000",
    "magnify_parasitics_by": "1.000000",
    "device_placement": "arrayed",
    "parasitic_placement": "arrayed",
    "show_parasitic_polygons": "off",
    "open_calibreview": "don't_open",
    "generate_spectre_netlist": "off",
}

# The keys the setup file holds, in the order `mgc_rve_save_setup_file` writes.
SETUP_KEYS = (
    "calibre_view_netlist_file",
    "output_library",
    "schematic_library",
    "cell_name",
    "cellmap_file",
    "calibreview_log_file",
    "calibreview_name",
    *DEFAULT_SETTINGS,
)

# "Calibre View generation completed with 0 WARNINGs and 0 ERRORs."
_SUMMARY = re.compile(r"Calibre View generation completed with (\d+) WARNINGs? and (\d+) ERRORs?")

# A few hundred elements take seconds; this only bounds a hang.
GENERATION_TIMEOUT_S = 600


def _skill_path(value: str | Path) -> str:
    text = str(value)
    if any(ch in text for ch in ('"', "\\", "\n")):
        raise ValueError(f"path cannot be passed to SKILL: {text!r}")
    if not Path(text).is_absolute():
        raise ValueError(f"path must be absolute; Virtuoso resolves it elsewhere: {text!r}")
    return f'"{text}"'


def setup_text(
    *,
    netlist: Path,
    library: str,
    cell: str,
    view: str,
    cellmap: Path,
    log_path: Path,
    schematic_library: str | None = None,
    settings: dict[str, str] | None = None,
) -> str:
    """Render one Calibre View setup file in the format Virtuoso itself writes."""
    merged = {**DEFAULT_SETTINGS, **(settings or {})}
    unknown = sorted(set(merged) - set(DEFAULT_SETTINGS))
    if unknown:
        raise ValueError(f"unknown Calibre View settings: {unknown}")
    if merged["open_calibreview"] not in OPEN_MODES:
        raise ValueError(f"open_calibreview must be one of {OPEN_MODES}")
    for path in (netlist, cellmap, log_path):
        _skill_path(path)
    entries = {
        "calibre_view_netlist_file": str(netlist),
        "output_library": require_identifier(library, "library"),
        "schematic_library": require_identifier(schematic_library or library, "schematic library"),
        "cell_name": require_identifier(cell, "cell"),
        "cellmap_file": str(cellmap),
        "calibreview_log_file": str(log_path),
        "calibreview_name": require_identifier(view, "view"),
        **merged,
    }
    return "".join(f"{key} : {entries[key]}\n" for key in SETUP_KEYS)


def parse_log_summary(text: str) -> dict[str, Any]:
    """Read Calibre View's completion line, or report that the log has none."""
    match = _SUMMARY.search(text)
    if not match:
        return {"completed": False}
    return {"completed": True, "warnings": int(match.group(1)), "errors": int(match.group(2))}


def calibre_skill_loaded_skill() -> str:
    return "if(isCallable('mgc_rve_run_pex) \"t\" \"nil\")"


def load_calibre_skill_skill() -> str:
    """Load Calibre's Virtuoso integration from the Calibre install Virtuoso sees."""
    return (
        'let((home) home = getShellEnvVar("MGC_HOME") '
        'unless(home error("MGC_HOME is not set in Virtuoso; Calibre SKILL cannot load")) '
        'load(strcat(home "/shared/pkgs/icv/tools/queryskl/calibre.OA.skl")))'
    )


def load_setup_skill(setup_path: Path) -> str:
    return f"mgc_rve_load_setup_file({_skill_path(setup_path)})"


def run_pex_skill(netlist: Path) -> str:
    return f"mgc_rve_run_pex({_skill_path(netlist)})"


def _run(client: Any, skill: str, context: str, timeout: int = 60) -> str:
    result = client.execute_skill(skill, timeout=timeout)
    if getattr(result, "errors", None):
        raise RuntimeError(f"{context}: {result.errors}")
    return str(getattr(result, "output", "") or "").strip().strip('"')


def ensure_calibre_skill(client: Any) -> bool:
    """Load Calibre's SKILL if needed; return whether it was already loaded."""
    if _run(client, calibre_skill_loaded_skill(), "Calibre SKILL lookup") == "t":
        return True
    _run(client, load_calibre_skill_skill(), "Calibre SKILL load", timeout=180)
    if _run(client, calibre_skill_loaded_skill(), "Calibre SKILL lookup") != "t":
        raise RuntimeError("Calibre SKILL loaded but mgc_rve_run_pex is still undefined")
    return False


def generate_calibre_view(
    client: Any,
    *,
    netlist: Path,
    library: str,
    cell: str,
    view: str,
    cellmap: Path,
    run_dir: Path,
    settings: dict[str, str] | None = None,
    replace: bool = False,
    check_and_save: bool = True,
) -> dict[str, Any]:
    """Generate one Calibre View and prove Calibre made it.

    An existing view is replaced only with ``replace``: its handles are
    released (windows closed, but never a cellview with unsaved changes) and it
    is deleted first, so the result cannot be a stale view that happened to
    survive.  A view opened in edit mode is left modified since its last
    extraction, which the netlister refuses (OSSHNL-109), so every generated
    view is put through Check and Save.

    ``check_and_save=False`` skips that step. Use it for large extracted views:
    the schematic connectivity extraction runs inside the live Virtuoso and, on a
    multi-megabyte parasitic schematic, blocks the GUI for tens of minutes. The
    view is generated without being opened (open mode "don't_open"), so it is not
    left modified; the record says the check was skipped.
    """
    require_identifier(library, "library")
    require_identifier(cell, "cell")
    require_identifier(view, "view")
    if not netlist.is_file():
        raise FileNotFoundError(f"PEX netlist is absent: {netlist}")
    if not cellmap.is_file():
        raise FileNotFoundError(f"Calibre View cellmap is absent: {cellmap}")

    run_dir = run_dir.resolve()
    setup_path = run_dir / "calibreview.setup"
    log_path = run_dir / "calview.log"
    # A summary left by an earlier run must never be read as this run's.
    log_path.unlink(missing_ok=True)
    setup_path.write_text(setup_text(
        netlist=netlist.resolve(), library=library, cell=cell, view=view,
        cellmap=cellmap.resolve(), log_path=log_path, settings=settings,
    ))
    record: dict[str, Any] = {
        "target": {"library": library, "cell": cell, "view": view},
        "netlist": str(netlist.resolve()),
        "setup": str(setup_path),
        "log": str(log_path),
    }

    record["calibre_skill_already_loaded"] = ensure_calibre_skill(client)

    existed = _run(client, view_exists_skill(library, cell, view), "view lookup") == "t"
    if existed and not replace:
        raise FileExistsError(f"{library}/{cell}/{view} exists; pass replace to regenerate it")
    if existed:
        record["released"] = release_cellview(
            client, library, cell, view, close_windows=True, release_write_handles=True)
        delete_view(client, library, cell, view)
    record["replaced_existing"] = existed

    _run(client, load_setup_skill(setup_path), "mgc_rve_load_setup_file")
    _run(client, run_pex_skill(netlist.resolve()), "mgc_rve_run_pex", timeout=GENERATION_TIMEOUT_S)

    log_text = log_path.read_text() if log_path.is_file() else ""
    record["summary"] = parse_log_summary(log_text)
    if not record["summary"]["completed"]:
        raise RuntimeError(f"Calibre View wrote no completion summary; see {log_path}")
    if record["summary"]["errors"]:
        raise RuntimeError(f"Calibre View reported {record['summary']['errors']} errors; see {log_path}")
    if _run(client, view_exists_skill(library, cell, view), "view lookup") != "t":
        raise FileNotFoundError(f"Calibre View reported success but wrote no {library}/{cell}/{view}")

    if not check_and_save:
        record["check_and_save"] = {"skipped": True, "reason": "check_and_save=False (large view; avoids blocking Virtuoso)"}
    else:
        record["check_and_save"] = check_and_save_cellview(client, library, cell, view)
    if record["check_and_save"].get("errors"):
        raise RuntimeError(
            f"Check and Save of {library}/{cell}/{view} reported "
            f"{record['check_and_save']['errors']} errors")

    record["properties"] = read_cellview_properties(client, library, cell, view)
    marker, expected = CALIBRE_VIEW_MARKER
    if record["properties"].get(marker) != expected:
        raise RuntimeError(f"{library}/{cell}/{view} carries no {marker}={expected} stamp")
    record["status"] = "completed"
    return record
