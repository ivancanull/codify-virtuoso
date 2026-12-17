"""Generic readout of a deck-experiment run: DC scalars, device operating points, sweep-point inventory.

Nothing here knows what a value means. A consuming project computes its
contract values (gain, bandwidth, swing, ...) with its own parsers over the
raw roots that the run and case manifests name.
"""

from __future__ import annotations

import json
import math
from numbers import Number
from pathlib import Path
import re
from typing import Any

from virtuoso_bridge.spectre.psf import read_psf_ascii, result_file

from .deck_runner import KIND, case_manifests


DC_RESULT_FILE = "dcOp.dc"
OPPOINT_RESULT_FILE = "dcOpInfo.info"
HB_SWEEP_PATTERN = r"^sweephb-(\d+)_hb\.fd\.pss_hb$"   # one file family per point; Spectre also writes .fi / .td siblings


def dc_scalars(psf_root: Path, filename: str = DC_RESULT_FILE) -> dict[str, float]:
    """Every finite real scalar of one DC result file, by its raw key."""
    data = read_psf_ascii(result_file(psf_root, filename))
    return {key: float(value) for key, value in data.items()
            if isinstance(value, Number) and not isinstance(value, bool) and math.isfinite(value)}


def operating_points(psf_root: Path, instances: list[str], fields: list[str],
                     filename: str = OPPOINT_RESULT_FILE) -> dict[str, dict[str, float]]:
    """Selected operating-point fields of named device instances from the per-instance STRUCT file.

    Instance names are the simulator's hierarchical names as written in the file (for example
    `DUT.X1.Q1.q`); a missing instance or field is an error, never a silent None.
    """
    data = read_psf_ascii(result_file(psf_root, filename))
    out: dict[str, dict[str, float]] = {}
    for instance in instances:
        row = {}
        for field in fields:
            key = "{}:{}".format(instance, field)
            if key not in data:
                raise ValueError("operating point {} lacks {}".format(instance, field))
            row[field] = data[key]
        out[instance] = row
    return out


def sweep_points(psf_root: Path, pattern: str = HB_SWEEP_PATTERN) -> dict[str, Any]:
    """Which indexed sweep-point files exist and how many are contiguous from index 0.

    A sweep that stopped converging leaves a gap or a short tail; the contiguous count is the longest prefix a
    whole-folder reader can be offered (see `prefix_links`). Reported, never repaired.
    """
    expression = re.compile(pattern)
    files: dict[int, Path] = {}
    for path in sorted(psf_root.iterdir()):
        match = expression.match(path.name)
        if match and path.is_file():
            index = int(match.group(1))
            if index in files:
                raise ValueError("pattern {!r} matches more than one file for sweep point {}: {}, {}".format(
                    pattern, index, files[index].name, path.name))
            files[index] = path
    contiguous = next(i for i in range(len(files) + 1) if i not in files)
    return {"files": {str(i): str(p) for i, p in sorted(files.items())}, "count": len(files),
            "contiguous_from_zero": contiguous, "missing_below_max": [i for i in range(max(files, default=-1) + 1) if i not in files]}


def prefix_links(psf_root: Path, points: int, into: Path, pattern: str = HB_SWEEP_PATTERN) -> Path:
    """Link the first `points` sweep files into a new folder, for a reader that loads a whole folder."""
    inventory = sweep_points(psf_root, pattern)
    if points < 1 or points > inventory["contiguous_from_zero"]:
        raise ValueError("prefix of {} points is not contiguous from zero (have {})".format(points, inventory["contiguous_from_zero"]))
    into.mkdir(parents=True)
    for index in range(points):
        source = Path(inventory["files"][str(index)])
        (into / source.name).symlink_to(source)
    return into


def run_summary(run_root: Path) -> dict[str, Any]:
    """Status of every case and test of one run, from its manifests only."""
    manifest = json.loads((run_root / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("kind") != KIND:
        raise ValueError("not a deck-experiment run: {}".format(run_root))
    cases = case_manifests(run_root)
    return {"run_root": str(run_root), "status": manifest["status"],
            "cases": {case: {"status": item["status"], "tests": {test: t["status"] for test, t in item["tests"].items()},
                             "raw_psf": {test: t.get("raw_psf") for test, t in item["tests"].items()}}
                      for case, item in cases.items()}}
