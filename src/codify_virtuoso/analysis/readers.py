"""Read raw simulation data in place: Touchstone files, EMX raw runs, deck-experiment runs and Spectre SP results.

Every reader checks the identity it can check (file present, declared port count, rendered-deck hash, completed
status) and raises on a mismatch: a setup defect is never returned as data.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
from typing import Any

import numpy as np

from virtuoso_bridge.spectre.psf import read_psf_ascii, result_file


@dataclass(frozen=True)
class Network:
    """An N-port: frequencies (Hz), S (F x N x N), real reference impedance per port (ohm), port names, source file."""

    f: np.ndarray
    s: np.ndarray
    z0: np.ndarray
    ports: tuple[str, ...]
    source: str

    @property
    def n(self) -> int:
        return self.s.shape[1]

    def index(self, port: str | int) -> int:
        if isinstance(port, int):
            if not 0 <= port < self.n:
                raise IndexError("port index {} outside 0..{}".format(port, self.n - 1))
            return port
        if port not in self.ports:
            raise KeyError("no port {!r}; ports are {}".format(port, list(self.ports)))
        return self.ports.index(port)


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# ------------------------------------------------------------------------------------------------ Touchstone

_SCALE = {"HZ": 1.0, "KHZ": 1e3, "MHZ": 1e6, "GHZ": 1e9}


def read_touchstone(path: Path, ports: list[str] | None = None) -> Network:
    """Touchstone 1.x (.sNp) or 2.0, S parameters, any N; formats RI, MA, DB; full, lower or upper matrix.

    `ports` names the ports in file order (default P1..PN). Touchstone 1 two-ports are stored S11 S21 S12 S22 and are
    reordered; Touchstone 2 follows its [Two-Port Data Order] keyword.
    """
    path = Path(path)
    match = re.search(r"\.s(\d+)p$", path.name, re.I)
    n = int(match.group(1)) if match else None
    unit, fmt, parameter, z0_default = "GHZ", "MA", "S", 50.0
    references: list[float] = []
    layout, order_21_12, version2 = "FULL", None, False
    numbers: list[float] = []
    in_reference = False

    for raw in path.read_text(errors="replace").splitlines():
        line = raw.split("!")[0].strip()
        if not line:
            continue
        if line.startswith("#"):
            tokens = line[1:].upper().split()
            unit = next((t for t in tokens if t in _SCALE), unit)
            fmt = next((t for t in tokens if t in ("RI", "MA", "DB")), fmt)
            parameter = next((t for t in tokens if t in ("S", "Y", "Z", "H", "G")), parameter)
            if "R" in tokens:
                z0_default = float(tokens[tokens.index("R") + 1])
            continue
        if line.startswith("["):
            in_reference = False
            key, _, rest = line.partition("]")
            key = key[1:].strip().upper()
            rest = rest.strip()
            if key == "VERSION":
                version2 = True
            elif key == "NUMBER OF PORTS":
                n = int(rest)
            elif key == "MATRIX FORMAT":
                layout = rest.upper()
            elif key == "TWO-PORT DATA ORDER":
                order_21_12 = rest.upper() == "21_12"
            elif key == "REFERENCE":
                references += [float(v) for v in rest.split()]
                in_reference = True
            continue
        if in_reference:
            references += [float(v) for v in line.split()]
            continue
        numbers += [float(v) for v in line.split()]

    if parameter != "S":
        raise ValueError("{}: only S-parameter files are read (found {})".format(path, parameter))
    if n is None:
        raise ValueError("{}: port count is neither in the name (.sNp) nor in [Number of Ports]".format(path))
    cells = n * n if layout == "FULL" else n * (n + 1) // 2
    width = 1 + 2 * cells
    if len(numbers) % width:
        raise ValueError("{}: {} numbers do not form rows of {} ({}-port, {})".format(path, len(numbers), width, n, layout))
    rows = np.array(numbers).reshape(-1, width)
    f = rows[:, 0] * _SCALE[unit]
    a, b = rows[:, 1::2], rows[:, 2::2]
    if fmt == "RI":
        v = a + 1j * b
    elif fmt == "MA":
        v = a * np.exp(1j * np.radians(b))
    else:
        v = 10 ** (a / 20) * np.exp(1j * np.radians(b))

    if layout == "FULL":
        s = v.reshape(-1, n, n)
    else:
        s = np.zeros((len(f), n, n), complex)
        index = [(i, j) for i in range(n) for j in (range(i + 1) if layout == "LOWER" else range(i, n))]
        for k, (i, j) in enumerate(index):
            s[:, i, j] = s[:, j, i] = v[:, k]
    if n == 2 and layout == "FULL" and (order_21_12 if version2 else True):
        s = s.transpose(0, 2, 1)

    if not references:
        references = [z0_default] * n
    elif len(references) == 1:
        references = references * n
    if len(references) != n:
        raise ValueError("{}: {} reference impedances for {} ports".format(path, len(references), n))
    names = tuple(ports) if ports is not None else tuple("P{}".format(k + 1) for k in range(n))
    if len(names) != n:
        raise ValueError("{}: {} port names for a {}-port".format(path, len(names), n))
    return Network(f=f, s=s, z0=np.array(references, float), ports=names, source=str(path))


# ------------------------------------------------------------------------------------------------ EMX raw run

def read_emx(raw_run: Path) -> Network:
    """One EMX raw run folder as written by `codify emx run`: its input.json port map and its network.sNp.

    Ports are the input's non-reference ports in declared order (EMX writes signal ports only; reference ports are the
    ground return). The run manifest must say completed.
    """
    raw_run = Path(raw_run)
    manifest = json.loads((raw_run / "manifest.json").read_text())
    if manifest.get("status") != "completed":
        raise ValueError("EMX run {} is {}".format(raw_run, manifest.get("status")))
    spec = json.loads((raw_run / "input.json").read_text())
    names = [p["pin"] for p in spec["ports"] if not p["reference"]]
    files = sorted(raw_run.glob("network.s*p"))
    if len(files) != 1:
        raise ValueError("{}: expected one network.sNp, found {}".format(raw_run, [f.name for f in files]))
    return read_touchstone(files[0], names)


# ------------------------------------------------------------------------------------------------ deck runs

def deck_case(run_root: Path, case: str, test: str) -> dict[str, Any]:
    """One (case, test) of a deck-experiment run: status completed, 0 Spectre errors, rendered deck hash unchanged.

    Returns the test record from the case manifest (raw_psf, rendered_deck, ...).
    """
    path = Path(run_root) / case / "manifest.json"
    manifest = json.loads(path.read_text())
    record = manifest["tests"].get(test)
    if record is None:
        raise KeyError("case {} has no test {}; tests are {}".format(case, test, list(manifest["tests"])))
    if record["status"] != "completed" or record.get("spectre_errors", 0):
        raise ValueError("{} / {} is {} with {} Spectre errors".format(case, test, record["status"], record.get("spectre_errors")))
    deck = Path(record["rendered_deck"])
    if sha256(deck) != record["rendered_deck_sha256"]:
        raise ValueError("rendered deck changed since the run: {}".format(deck))
    return record


def psf(run_root: Path, case: str, test: str, filename: str) -> dict[str, Any]:
    """One PSF-ASCII result file of a completed (case, test), as the raw key -> value mapping."""
    record = deck_case(run_root, case, test)
    return read_psf_ascii(result_file(Path(record["raw_psf"]), filename))


def read_sp_psf(path: Path) -> Network:
    """A Spectre `sp` result in PSF-ASCII, any port count; ports named by their port instance, references from the
    header."""
    text = Path(path).read_text(encoding="ascii", errors="replace")
    head, body = text.split("\nVALUE\n", 1)
    n = int(re.search(r'"number of ports" (\d+)', head).group(1))
    references = re.findall(r'"([^"]+):r" ([-+0-9.eE]+)', head)
    if len(references) != n:
        raise ValueError("{}: {} port references for {} ports".format(path, len(references), n))
    names = tuple(name for name, _ in references)
    z0 = np.array([float(value) for _, value in references])

    freq, matrices, current = [], [], None
    for name, cplx, real in re.findall(r'"(\w+)"\s+(?:\(([^)]*)\)|(\S+))', body):
        if name == "freq":
            freq.append(float(real))
            current = np.zeros((n, n), complex)
            matrices.append(current)
        else:
            m = re.fullmatch(r"s(\d+)_(\d+)|s(\d)(\d)", name)
            if m and current is not None:
                i, j = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
                re_part, im_part = map(float, cplx.split())
                current[int(i) - 1, int(j) - 1] = complex(re_part, im_part)
    return Network(f=np.array(freq), s=np.array(matrices), z0=z0, ports=names, source=str(path))


def deck_sp(run_root: Path, case: str, test: str, filename: str = "sp.sp") -> Network:
    """The SP result of a completed (case, test) as a Network."""
    record = deck_case(run_root, case, test)
    return read_sp_psf(result_file(Path(record["raw_psf"]), filename))
