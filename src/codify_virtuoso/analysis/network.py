"""Calculations on general N-port networks (`readers.Network`).

Conventions: real reference impedance per port; Z = D (I + S)(I - S)^-1 D with D = diag(sqrt(z0)). Port reduction
terminates the dropped ports in open, short, their reference, or a given impedance. Two-port-only figures (mu,
bandwidth) take a two-port, normally obtained by reducing or mode-converting a larger network first.
"""

from __future__ import annotations

from dataclasses import replace
import math
from typing import Iterable, Sequence

import numpy as np

from .readers import Network


Port = str | int


# ------------------------------------------------------------------------------------------------ conversions

def z_matrix(net: Network) -> np.ndarray:
    """Z (F x N x N) in ohm."""
    eye = np.eye(net.n)
    d = np.diag(np.sqrt(net.z0))
    return np.array([d @ (eye + m) @ np.linalg.inv(eye - m) @ d for m in net.s])


def y_matrix(net: Network) -> np.ndarray:
    """Y (F x N x N) in siemens."""
    eye = np.eye(net.n)
    d_inv = np.diag(1 / np.sqrt(net.z0))
    return np.array([d_inv @ (eye - m) @ np.linalg.inv(eye + m) @ d_inv for m in net.s])


def s_from_z(z: np.ndarray, z0: np.ndarray) -> np.ndarray:
    eye = np.eye(z.shape[1])
    d_inv = np.diag(1 / np.sqrt(z0))
    out = []
    for m in z:
        zn = d_inv @ m @ d_inv
        out.append((zn - eye) @ np.linalg.inv(zn + eye))
    return np.array(out)


# ------------------------------------------------------------------------------------------------ port reduction

def reduce(net: Network, keep: Sequence[Port], others: str | float | complex | dict = "z0") -> Network:
    """Keep `keep` (in that order) and terminate every other port.

    `others` is "open", "short", "z0" (each port's own reference), an impedance in ohm, or a dict port -> one of
    those (ports not in the dict take "z0"). Exact: Z_kk - Z_ko (Z_oo + Z_L)^-1 Z_ok, with open ports removed from Z.
    """
    kept = [net.index(p) for p in keep]
    if len(set(kept)) != len(kept):
        raise ValueError("a port is kept twice: {}".format(list(keep)))
    rest = [k for k in range(net.n) if k not in kept]

    def load(k: int):
        spec = others.get(net.ports[k], others.get(k, "z0")) if isinstance(others, dict) else others
        if spec == "open":
            return None
        if spec == "short":
            return 0.0
        if spec == "z0":
            return float(net.z0[k])
        return complex(spec)

    loaded = [(k, load(k)) for k in rest]
    terminated = [k for k, value in loaded if value is not None]
    z = z_matrix(net)
    zkk = z[:, kept][:, :, kept]
    if terminated:
        zl = np.diag([value for _, value in loaded if value is not None])
        zko = z[:, kept][:, :, terminated]
        zok = z[:, terminated][:, :, kept]
        zoo = z[:, terminated][:, :, terminated]
        zkk = np.array([a - b @ np.linalg.inv(c + zl) @ d for a, b, c, d in zip(zkk, zko, zoo, zok)])
    z0 = net.z0[kept]
    return replace(net, s=s_from_z(zkk, z0), z0=z0, ports=tuple(net.ports[k] for k in kept))


def mixed_mode(net: Network, pairs: Sequence[tuple[Port, Port]]) -> dict[str, np.ndarray]:
    """Mixed-mode blocks for the given (P, N) port pairs, which must cover every port and share a reference per pair.

    Returns {"dd", "dc", "cd", "cc"} (each F x M x M, M = number of pairs), with d = (P - N)/sqrt2, c = (P + N)/sqrt2:
    the same transform as the optimization engine's 4-port reader, for any number of pairs.
    """
    index = [(net.index(p), net.index(n)) for p, n in pairs]
    used = [k for pair in index for k in pair]
    if sorted(used) != list(range(net.n)):
        raise ValueError("pairs must use every port exactly once; reduce the network first")
    for p, n in index:
        if net.z0[p] != net.z0[n]:
            raise ValueError("ports {} and {} have different references".format(net.ports[p], net.ports[n]))
    m = len(index)
    t = np.zeros((2 * m, net.n))
    for k, (p, n) in enumerate(index):
        t[k, p], t[k, n] = 1, -1
        t[m + k, p], t[m + k, n] = 1, 1
    t /= math.sqrt(2.0)
    smm = np.einsum("ij,fjk,lk->fil", t, net.s, t)
    return {"dd": smm[:, :m, :m], "dc": smm[:, :m, m:], "cd": smm[:, m:, :m], "cc": smm[:, m:, m:]}


# ------------------------------------------------------------------------------------------------ loops

def loop_impedance(net: Network, a: Port, b: Port, others: str | float | complex | dict = "open") -> np.ndarray:
    """Impedance seen between ports a and b in series (the loop a -> b), the other ports terminated as in `reduce`.

    Z_aa + Z_bb - Z_ab - Z_ba of the reduced two-port. Default "open" is the series inductance of a two-terminal
    structure between its two ports, both referenced to the common ground.
    """
    z = z_matrix(reduce(net, [a, b], others))
    return z[:, 0, 0] + z[:, 1, 1] - z[:, 0, 1] - z[:, 1, 0]


def mutual_impedance(net: Network, loop1: tuple[Port, Port], loop2: tuple[Port, Port],
                     others: str | float | complex | dict = "open") -> np.ndarray:
    """Mutual impedance between loops (a, b) and (c, d): Z_ac - Z_ad - Z_bc + Z_bd, other ports terminated."""
    ports = [loop1[0], loop1[1], loop2[0], loop2[1]]
    z = z_matrix(reduce(net, ports, others))
    return z[:, 0, 2] - z[:, 0, 3] - z[:, 1, 2] + z[:, 1, 3]


def inductance(z: np.ndarray, f: np.ndarray) -> np.ndarray:
    """L = Im(Z) / (2 pi f), henry."""
    return z.imag / (2 * math.pi * f)


def quality_factor(z: np.ndarray) -> np.ndarray:
    return z.imag / z.real


def coupling(net: Network, loop1: tuple[Port, Port], loop2: tuple[Port, Port],
             others: str | float | complex | dict = "open") -> np.ndarray:
    """Coupling factor k = M / sqrt(L1 L2) from the imaginary parts of the mutual and loop impedances."""
    z = z_matrix(reduce(net, [loop1[0], loop1[1], loop2[0], loop2[1]], others))   # both loops open-circuited
    z1 = z[:, 0, 0] + z[:, 1, 1] - z[:, 0, 1] - z[:, 1, 0]
    z2 = z[:, 2, 2] + z[:, 3, 3] - z[:, 2, 3] - z[:, 3, 2]
    zm = z[:, 0, 2] - z[:, 0, 3] - z[:, 1, 2] + z[:, 1, 3]
    return zm.imag / np.sqrt(z1.imag * z2.imag)


# ------------------------------------------------------------------------------------------------ bands and points

def band(f: np.ndarray, values: np.ndarray, start: float, stop: float) -> np.ndarray:
    """Samples with start <= f <= stop; raises when the band holds none."""
    mask = (f >= start) & (f <= stop)
    if not mask.any():
        raise ValueError("no samples between {:g} and {:g} Hz".format(start, stop))
    return values[mask]


def band_mean(f: np.ndarray, values: np.ndarray, start: float, stop: float) -> float:
    """Arithmetic mean over the samples in the band (not frequency-weighted)."""
    return float(np.mean(band(f, values, start, stop)))


def at(f: np.ndarray, values: np.ndarray, frequency: float, tolerance: float = 1.0) -> complex | float:
    """The sample exactly at `frequency` (within tolerance, Hz); never interpolates."""
    k = int(np.argmin(np.abs(f - frequency)))
    if abs(f[k] - frequency) > tolerance:
        raise ValueError("no sample at {:g} Hz (nearest {:g})".format(frequency, f[k]))
    return values[k]


def db(values: np.ndarray) -> np.ndarray:
    return 20 * np.log10(np.maximum(np.abs(values), 1e-300))


def first_drop(f: np.ndarray, values_db: np.ndarray, reference_at: float, drop_db: float = 3.0) -> float | None:
    """First frequency where the dB curve falls `drop_db` below its value at `reference_at`, linearly interpolated
    between the bracketing samples; None when it never does inside the sweep (the engine's bandwidth definition)."""
    threshold = float(at(f, values_db, reference_at)) - drop_db
    for k in range(len(f) - 1):
        left, right = values_db[k], values_db[k + 1]
        if left > threshold >= right:
            return float(f[k] + (threshold - left) / (right - left) * (f[k + 1] - f[k]))
    return None


# ------------------------------------------------------------------------------------------------ two-port figures

def mu(s2: np.ndarray) -> np.ndarray:
    """Edwards-Sinsky mu per sample of a two-port S (F x 2 x 2)."""
    s11, s21, s12, s22 = s2[:, 0, 0], s2[:, 1, 0], s2[:, 0, 1], s2[:, 1, 1]
    delta = s11 * s22 - s12 * s21
    return (1 - np.abs(s11) ** 2) / (np.abs(s22 - delta * np.conj(s11)) + np.abs(s12 * s21))


# ------------------------------------------------------------------------------------------------ validity

def validity(net: Network, *, expected_ports: Iterable[str] | None = None) -> dict:
    """Facts about whether the data can be trusted; the analyst decides what is acceptable.

    passivity: largest singular value of S over the sweep (> 1 means the data generate power) and where;
    reciprocity: largest |S - S^T|; lowest frequency in the file (data below it are extrapolated by any simulator);
    missing / extra ports against an expected list.
    """
    sigma = np.array([np.linalg.svd(m, compute_uv=False)[0] for m in net.s])
    k = int(np.argmax(sigma))
    asym = np.abs(net.s - net.s.transpose(0, 2, 1)).max(axis=(1, 2))
    j = int(np.argmax(asym))
    out = {"ports": net.n, "points": len(net.f), "f_min_hz": float(net.f.min()), "f_max_hz": float(net.f.max()),
           "max_singular_value": float(sigma[k]), "max_singular_value_at_hz": float(net.f[k]),
           "max_reciprocity_error": float(asym[j]), "max_reciprocity_error_at_hz": float(net.f[j]),
           "finite": bool(np.isfinite(net.s).all())}
    if expected_ports is not None:
        expected = list(expected_ports)
        out["missing_ports"] = [p for p in expected if p not in net.ports]
        out["extra_ports"] = [p for p in net.ports if p not in expected]
    return out
