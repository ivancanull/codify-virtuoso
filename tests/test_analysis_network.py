"""Readers and N-port calculations on small synthetic networks with known answers."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from codify_virtuoso.analysis import network as nw
from codify_virtuoso.analysis.readers import Network, read_sp_psf, read_touchstone


F = np.array([1e9, 10e9, 100e9])


def series_inductor_net(l_h: float, r: float = 0.0, z0: float = 50.0, g: float = 1e-6) -> Network:
    """Two-port with a series impedance Z = r + j w L between ports A and B, plus a negligible shunt conductance g
    at each port (a pure series element has no Z matrix)."""
    y = []
    for f in F:
        ys = 1 / (r + 2j * math.pi * f * l_h)
        y.append(np.array([[ys + g, -ys], [-ys, ys + g]]))
    z = np.array([np.linalg.inv(m) for m in y])
    return Network(f=F, s=nw.s_from_z(z, np.array([z0, z0])), z0=np.array([z0, z0]), ports=("A", "B"), source="synthetic")


def write_touchstone(path: Path, net: Network, *, version2: bool, layout: str = "FULL") -> None:
    n = net.n
    lines = ["! synthetic"]
    if version2:
        lines += ["[Version] 2.0", "# Hz S RI R 50", "[Number of Ports] {}".format(n)]
        if n == 2:
            lines.append("[Two-Port Data Order] 12_21")
        lines += ["[Number of Frequencies] {}".format(len(net.f)), "[Matrix Format] {}".format(layout), "[Network Data]"]
    else:
        lines.append("# Hz S RI R 50")
    for f, m in zip(net.f, net.s):
        if version2:
            cells = [m[i, j] for i in range(n) for j in (range(i + 1) if layout == "LOWER" else range(n))]
        else:
            cells = [m[0, 0], m[1, 0], m[0, 1], m[1, 1]] if n == 2 else list(m.reshape(-1))
        lines.append(" ".join(["{:.12e}".format(f)] + ["{:.12e} {:.12e}".format(c.real, c.imag) for c in cells]))
    if version2:
        lines.append("[End]")
    path.write_text("\n".join(lines) + "\n")


def asymmetric_net() -> Network:
    """A non-reciprocal two-port, so S21 / S12 order mistakes are visible."""
    s = np.array([[[0.1, 0.02], [0.9, 0.2]]] * len(F), complex)
    return Network(f=F, s=s, z0=np.array([50.0, 50.0]), ports=("P1", "P2"), source="synthetic")


@pytest.mark.parametrize("version2", [False, True])
def test_touchstone_two_port_order_is_s21_not_s12(tmp_path: Path, version2: bool) -> None:
    net = asymmetric_net()
    path = tmp_path / "x.s2p"
    write_touchstone(path, net, version2=version2)
    assert np.allclose(read_touchstone(path).s, net.s)


def test_touchstone_lower_triangle_many_ports(tmp_path: Path) -> None:
    rng = np.random.default_rng(1)
    a = rng.normal(size=(len(F), 5, 5)) * 0.1 + 1j * rng.normal(size=(len(F), 5, 5)) * 0.1
    s = (a + a.transpose(0, 2, 1)) / 2
    net = Network(f=F, s=s, z0=np.full(5, 50.0), ports=tuple("ABCDE"), source="synthetic")
    path = tmp_path / "x.s5p"
    write_touchstone(path, net, version2=True, layout="LOWER")
    back = read_touchstone(path, list("ABCDE"))
    assert np.allclose(back.s, s) and back.ports == tuple("ABCDE")


def test_loop_inductance_and_resistance_of_a_series_element() -> None:
    net = series_inductor_net(30e-12, r=0.5)
    z = nw.loop_impedance(net, "A", "B")
    assert np.allclose(nw.inductance(z, F), 30e-12)
    assert np.allclose(z.real, 0.5, atol=1e-3)            # within the 1 uS shunt's effect


def test_reduce_open_short_and_reference_terminations() -> None:
    net = series_inductor_net(30e-12)
    zl = 2j * math.pi * F * 30e-12
    assert np.allclose(nw.z_matrix(nw.reduce(net, ["A"], "short"))[:, 0, 0], zl, atol=1e-3)  # B shorted: Z_in = jwL
    assert np.allclose(nw.reduce(net, ["A"], "open").s[:, 0, 0], 1.0, atol=1e-3)         # B open: no path to ground
    assert np.allclose(nw.reduce(net, ["A"], "z0").s[:, 0, 0], net.s[:, 0, 0])           # B in its reference = S11


def test_mixed_mode_of_a_balanced_pair_has_no_conversion() -> None:
    thru = np.zeros((len(F), 4, 4), complex)
    thru[:, 2, 0] = thru[:, 0, 2] = thru[:, 3, 1] = thru[:, 1, 3] = 1.0   # IP -> OP, IN -> ON
    net = Network(f=F, s=thru, z0=np.full(4, 50.0), ports=("IP", "IN", "OP", "ON"), source="synthetic")
    mm = nw.mixed_mode(net, [("IP", "IN"), ("OP", "ON")])
    assert np.allclose(mm["dd"][:, 1, 0], 1.0) and np.allclose(mm["dc"], 0) and np.allclose(mm["cd"], 0)
    with pytest.raises(ValueError):
        nw.mixed_mode(net, [("IP", "IN")])                                 # every port must be paired


def test_coupling_of_two_coupled_inductors() -> None:
    l1, l2, k = 30e-12, 20e-12, 0.4
    m = k * math.sqrt(l1 * l2)
    # loops A-a and B-b; a and b are the grounded ends, modeled by a small self impedance
    z = np.array([2j * math.pi * f * np.array([[l1, 0, m, 0], [0, 0, 0, 0], [m, 0, l2, 0], [0, 0, 0, 0]])
                  + np.eye(4) * 1e-3 for f in F])
    net = Network(f=F, s=nw.s_from_z(z, np.full(4, 50.0)), z0=np.full(4, 50.0), ports=("A", "a", "B", "b"),
                  source="synthetic")
    assert np.allclose(nw.coupling(net, ("A", "a"), ("B", "b")), k, atol=1e-6)


def test_first_drop_interpolates_and_returns_none_when_absent() -> None:
    f = np.array([1e9, 2e9, 3e9])
    assert nw.first_drop(f, np.array([10.0, 8.0, 6.0]), 1e9) == pytest.approx(2.5e9)
    assert nw.first_drop(f, np.array([10.0, 9.0, 8.0]), 1e9) is None


def test_mu_of_a_matched_attenuator_exceeds_one() -> None:
    s = np.array([[[0, 0.5], [0.5, 0]]] * 3, complex)
    assert np.allclose(nw.mu(s), 4.0)          # (1 - 0) / (0 + 0.25)


def test_validity_flags_nonreciprocal_data_and_missing_ports() -> None:
    v = nw.validity(asymmetric_net(), expected_ports=["P1", "P2", "P3"])
    assert v["max_reciprocity_error"] == pytest.approx(0.88)
    assert v["missing_ports"] == ["P3"] and v["extra_ports"] == []


def test_sp_psf_reader_any_port_count(tmp_path: Path) -> None:
    head = ['HEADER', '"number of ports" 3'] + ['"PORT{}:r" {}'.format(k, z) for k, z in ((1, 50), (2, 50), (3, 40))]
    body = []
    for f in (1e9, 2e9):
        body.append('"freq" {}'.format(f))
        body += ['"s{}{}" ({} {})'.format(i, j, i / 10, j / 100) for j in range(1, 4) for i in range(1, 4)]
    path = tmp_path / "sp.sp"
    path.write_text("\n".join(head + ["TYPE", "VALUE"] + body + ["END"]) + "\n")
    net = read_sp_psf(path)
    assert net.ports == ("PORT1", "PORT2", "PORT3") and list(net.z0) == [50, 50, 40]
    assert net.s[0, 2, 1] == complex(0.3, 0.02)
