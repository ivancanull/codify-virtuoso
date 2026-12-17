"""Apply one manifest design point to an existing saved Maestro view, in place.

A design point is a change of variable values only. It is written into the saved setup with the
existing variable sync, never by deleting and recreating the view, so the view's run history
survives. Before any write, the manifest's values are checked against the exported Spectre deck
the point was simulated from, and no open Maestro session may hold the view.
"""

from __future__ import annotations

import fnmatch
import hashlib
import re
import subprocess
from pathlib import Path
from typing import Any, Mapping

from .maestro_common import maestro_sessions_on_view
from .maestro_multi_analysis import sync_saved_variables, validate_manifest
from .maestro_readback import read_saved_maestro_setup, setup_sha256
from .standalone_spectre_runner import _ASSIGNMENT, _parameter_span

# Spectre scale factors (M is mega, m is milli).
_SCALE = {"T": 1e12, "G": 1e9, "M": 1e6, "K": 1e3, "k": 1e3, "m": 1e-3, "u": 1e-6, "n": 1e-9,
          "p": 1e-12, "f": 1e-15, "a": 1e-18}
_NUMBER = re.compile(r"^([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)([TGMKkmunpfa]?)$")
_RELATIVE_TOLERANCE = 1e-12


def spice_number(text: str) -> float | None:
    """Value of a plain Spectre number with an optional scale suffix, else None (an expression)."""
    match = _NUMBER.match(str(text).strip())
    if match is None:
        return None
    return float(match.group(1)) * _SCALE.get(match.group(2), 1.0)


def same_value(left: str, right: str) -> bool:
    """Numbers compare by value ('15p' == '15.0p' == '1.5e-11'); anything else as exact text."""
    a, b = spice_number(left), spice_number(right)
    if a is None or b is None:
        return str(left).strip() == str(right).strip()
    return abs(a - b) <= _RELATIVE_TOLERANCE * max(abs(a), abs(b), 1e-300)


def deck_parameters(text: str) -> dict[str, str]:
    """Assignments of the deck's top-level parameters statement; a repeated name is an error."""
    start, end = _parameter_span(text)
    values: dict[str, str] = {}
    for match in _ASSIGNMENT.finditer(text[start:end]):
        name, value = match.group(1), match.group(2)
        if name in values:
            raise ValueError("deck parameters statement assigns {} twice".format(name))
        values[name] = value
    return values


def compare_to_deck(variables: Mapping[str, str], parameters: Mapping[str, str]) -> list[dict[str, str | None]]:
    """Every manifest variable (TEMP excluded: it is a simulator option) must equal the deck value."""
    mismatches: list[dict[str, str | None]] = []
    for name, value in sorted(variables.items()):
        if name == "TEMP":
            continue
        deck = parameters.get(name)
        if deck is None or not same_value(str(value), deck):
            mismatches.append({"name": name, "manifest": str(value), "deck": deck})
    return mismatches


def check_design_point(manifest: Mapping[str, Any], source_deck: Path) -> dict[str, Any]:
    """Offline gate: the manifest variables are exactly the values of the simulated deck."""
    validate_manifest(manifest)
    text = source_deck.read_text(encoding="utf-8")
    mismatches = compare_to_deck(manifest["variables"], deck_parameters(text))
    if mismatches:
        raise ValueError("manifest variables differ from the source deck: {}".format(mismatches))
    return {
        "source_deck": str(source_deck.resolve()),
        "source_deck_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "variables_checked": sum(1 for name in manifest["variables"] if name != "TEMP"),
        "status": "matched",
    }


def guard_sessions(client: Any, library: str, cell: str, view: str, *, close_background: bool) -> list[str]:
    """Refuse a GUI session on the view; close background sessions on it only when asked."""
    held = maestro_sessions_on_view(client, library, cell, view=view)
    gui = [entry["title"] for entry in held if entry["gui"]]
    if gui:
        raise RuntimeError("Maestro window(s) hold {}/{}/{}; close them first: {}".format(library, cell, view, gui))
    background = [str(entry["session"]) for entry in held]
    if background and not close_background:
        raise RuntimeError(
            "background Maestro session(s) {} hold {}/{}/{}; rerun with --close-background-sessions".format(
                background, library, cell, view
            )
        )
    for session in background:
        client.maestro.close_session(session)
    return background


def apply_design_point(client: Any, manifest: Mapping[str, Any], *, source_deck: Path, close_background: bool) -> dict[str, Any]:
    """Check, guard, sync the variables in place, and verify them in a fresh readback."""
    deck_check = check_design_point(manifest, source_deck)
    maestro = manifest["maestro"]
    library, cell, view = maestro["library"], maestro["cell"], maestro.get("view", "maestro")
    closed = guard_sessions(client, library, cell, view, close_background=close_background)
    applied = sync_saved_variables(client, dict(manifest))

    session = client.maestro.open_session(library, cell, view=view)
    try:
        readback = read_saved_maestro_setup(client, library, cell, session=session, view=view)
    finally:
        client.maestro.close_session(session)
    saved = {test["name"]: test["variables"] for test in readback["tests"]}
    differences = [
        {"test": test, "name": name, "applied": value, "saved": saved.get(test, {}).get(name)}
        for test, variables in applied.items()
        for name, value in sorted(variables.items())
        if saved.get(test, {}).get(name) is None or not same_value(value, saved[test][name])
    ]
    if differences:
        raise RuntimeError("saved Maestro variables differ from the manifest after sync: {}".format(differences))
    return {
        "deck_check": deck_check,
        "closed_background_sessions": closed,
        "applied_variables": applied,
        "readback_setup_sha256": setup_sha256(readback),
        "status": "l2_design_point_verified",
    }


# PSF files the contract readers use: DC operating point and device info, S-parameters, HB harmonic phasors.
READER_PSF_FILES = ("dcOp.dc", "dcOpInfo.info", "sp.sp", "*.fd.pss_hb")


def _convert_psf_dir(source: Path, target: Path, psf_bin: Path, only: tuple[str, ...] | None = None) -> dict[str, Any]:
    target.mkdir(parents=True)
    files: dict[str, str] = {}
    skipped: dict[str, str] = {}
    excluded: list[str] = []
    for path in sorted(p for p in source.iterdir() if p.is_file()):
        if only is not None and not any(fnmatch.fnmatchcase(path.name, pattern) for pattern in only):
            excluded.append(path.name)
            continue
        done = subprocess.run([str(psf_bin), "-i", str(path), "-o", str(target / path.name)],
                              capture_output=True, text=True, check=False)
        if done.returncode == 0 and (target / path.name).is_file():
            files[path.name] = hashlib.sha256((target / path.name).read_bytes()).hexdigest()
        else:
            (target / path.name).unlink(missing_ok=True)
            skipped[path.name] = (done.stderr or done.stdout).strip()[-300:]
    return {"source": str(source), "target": str(target), "files_sha256": files, "skipped": skipped, "excluded": excluded}


def convert_history_psf(results_dir: str, history: str, tests: list[str], out_root: Path, psf_bin: Path,
                        only: tuple[str, ...] | None = None) -> dict[str, Any]:
    """Copy every point's PSF of one explicit history to PSF-ASCII.

    `only` limits the copy to file names matching these patterns (e.g. READER_PSF_FILES); the rest is listed as
    excluded. None copies every readable file.

    A single-point history keeps the layout <out_root>/<test>/psf; a history with several points (one per
    corner and corner temperature) is copied as <out_root>/<point>/<test>/psf and recorded under "points".
    Files the psf tool cannot read (logs, run objects) are listed as skipped, not copied.
    """
    parts = Path(results_dir).parts
    if history not in parts:
        raise ValueError("results path {} does not contain history {}".format(results_dir, history))
    history_root = Path(*parts[: parts.index(history) + 1])
    if out_root.exists():
        raise FileExistsError("PSF-ASCII destination already exists: {}".format(out_root))
    points = sorted((p.name for p in history_root.iterdir() if p.is_dir() and p.name.isdigit()), key=int)
    if not points:
        raise FileNotFoundError("history {} has no point directories".format(history_root))
    record: dict[str, Any] = {"history": history, "history_root": str(history_root), "out_root": str(out_root),
                              "psf_bin": str(psf_bin), "only": list(only) if only is not None else None}
    converted: dict[str, dict[str, Any]] = {}
    for point in points:
        converted[point] = {}
        for test in tests:
            source = history_root / point / test / "psf"
            if not source.is_dir():
                raise FileNotFoundError("no PSF directory for point {} test {}: {}".format(point, test, source))
            target = out_root / test / "psf" if len(points) == 1 else out_root / point / test / "psf"
            converted[point][test] = _convert_psf_dir(source, target, psf_bin, only)
    if len(points) == 1:
        record["tests"] = converted[points[0]]
    else:
        record["points"] = converted
    return record
