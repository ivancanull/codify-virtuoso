#!/usr/bin/env python3
"""Offline checks for EMX ground ports: port inductance, DC connectivity, hierarchy wiring, solver warnings.

Reads saved files only (Touchstone, Spectre netlist, EMX solver log). Needs numpy. No Virtuoso, no simulation.

  matrix   L/R matrix of every port at chosen frequencies, plus common/differential pairs
  dc       resistance from each port to the reference at the lowest frequency (DC point when present)
  netlist  for every instance of an n-port wrapper, list what each terminal net also connects to
  log      EMX warnings, port and access-direction messages

Examples:
  emx_port_check.py matrix net.s4p --ports A,B,G1,G2 --freq 10e9,100e9 --pair G1:G2
  emx_port_check.py dc net.s4p --ports A,B,G1,G2 --ground G1,G2
  emx_port_check.py netlist input.scs --master WRAPPER --ground-terminals G1,G2 --ref-terminal G_REF
  emx_port_check.py log solver.log
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np

# ---------------------------------------------------------------------------------------------- Touchstone


def read_touchstone(path: Path, n: int | None = None):
    """Touchstone v1 or v2 (Full/Lower/Upper), RI/MA/DB, S parameters. Returns f [Hz], S [k,n,n], z0."""
    opts, nums, fmt_matrix = None, [], "Full"
    text = path.read_text().splitlines()
    for line in text:
        line = line.split("!")[0].strip()
        if not line:
            continue
        if line.startswith("["):
            key = line.lower()
            if key.startswith("[number of ports]"):
                n = int(line.split("]")[1])
            if key.startswith("[matrix format]"):
                fmt_matrix = line.split("]")[1].strip().capitalize()
            continue
        if line.startswith("#"):
            opts = line.upper().split()
            continue
        nums += [float(x) for x in line.split()]
    if n is None:
        m = re.search(r"\.s(\d+)p$", path.name, re.I)
        n = int(m[1])
    unit = {"HZ": 1, "KHZ": 1e3, "MHZ": 1e6, "GHZ": 1e9}[opts[1]]
    fmt = opts[3]
    z0 = float(opts[opts.index("R") + 1])
    if fmt_matrix == "Lower":
        pairs = [(i, j) for i in range(n) for j in range(i + 1)]
    elif fmt_matrix == "Upper":
        pairs = [(i, j) for i in range(n) for j in range(i, n)]
    else:
        pairs = [(i, j) for i in range(n) for j in range(n)]
        if n == 2:  # v1 two-port order: 11 21 12 22
            pairs = [(0, 0), (1, 0), (0, 1), (1, 1)]
    rec = 1 + 2 * len(pairs)
    a = np.array(nums).reshape(-1, rec)
    f = a[:, 0] * unit
    S = np.zeros((len(f), n, n), complex)
    for k, (i, j) in enumerate(pairs):
        x, y = a[:, 1 + 2 * k], a[:, 2 + 2 * k]
        v = {"RI": x + 1j * y, "MA": x * np.exp(1j * np.radians(y)), "DB": 10 ** (x / 20) * np.exp(1j * np.radians(y))}[fmt]
        S[:, i, j] = v
        if fmt_matrix != "Full":
            S[:, j, i] = v
    return f, S, z0


def z_of(S, z0):
    I = np.eye(S.shape[-1])
    return z0 * (I + S) @ np.linalg.inv(I - S)


def y_of(S, z0):
    I = np.eye(S.shape[-1])
    return (I - S) @ np.linalg.inv(I + S) / z0


def names_for(args, n):
    names = args.ports.split(",") if args.ports else [f"P{i + 1}" for i in range(n)]
    if len(names) != n:
        sys.exit(f"--ports gives {len(names)} names for a {n}-port file")
    return names


# ---------------------------------------------------------------------------------------------- commands


def cmd_matrix(args):
    f, S, z0 = read_touchstone(Path(args.touchstone))
    names = names_for(args, S.shape[1])
    out = {}
    for fx in [float(x) for x in args.freq.split(",")]:
        i = int(np.argmin(abs(f - fx)))
        if f[i] == 0:
            continue
        w = 2 * np.pi * f[i]
        Z = z_of(S[i], z0)
        rec = {"frequency_hz": f[i], "L_pH": {}, "R_ohm": {}}
        for a, na in enumerate(names):
            rec["L_pH"][na] = {nb: round(Z[a, b].imag / w * 1e12, 3) for b, nb in enumerate(names)}
            rec["R_ohm"][na] = {nb: round(Z[a, b].real, 4) for b, nb in enumerate(names)}
        for pair in args.pair or []:
            p, q = (names.index(x) for x in pair.split(":"))
            Lpp, Lqq, Lpq = (Z[p, p].imag / w * 1e12, Z[q, q].imag / w * 1e12, Z[p, q].imag / w * 1e12)
            rec.setdefault("pairs", {})[pair] = {"common_mode_per_side_pH": round((Lpp + Lqq) / 2 + Lpq, 3),
                                                 "differential_per_side_pH": round((Lpp + Lqq) / 2 - Lpq, 3)}
        for series in args.series or []:
            # series element between two signal ports with every other port shorted to the reference
            p, q = (names.index(x) for x in series.split(":"))
            Y = y_of(S[i], z0)
            Zs = -1 / Y[p, q]
            rec.setdefault("series", {})[series] = {"L_pH": round(Zs.imag / w * 1e12, 3), "R_ohm": round(Zs.real, 4),
                                                    "note": "pi series element, other ports shorted to reference"}
        out[f"{f[i] / 1e9:g}GHz"] = rec
    emit(args, out, lambda: print_matrix(out, names))


def print_matrix(out, names):
    for key, rec in out.items():
        print(f"== {key}: open-circuit inductance matrix (pH), other ports open")
        print("        " + "".join(f"{n:>10s}" for n in names))
        for a in names:
            print(f"{a:>8s}" + "".join(f"{rec['L_pH'][a][b]:10.2f}" for b in names))
        for k, v in rec.get("pairs", {}).items():
            print(f"  pair {k}: CM {v['common_mode_per_side_pH']:.2f} pH/side, DM {v['differential_per_side_pH']:.2f} pH/side")
        for k, v in rec.get("series", {}).items():
            print(f"  series {k}: {v['L_pH']:.2f} pH, {v['R_ohm']:.3f} ohm")


def cmd_dc(args):
    f, S, z0 = read_touchstone(Path(args.touchstone))
    names = names_for(args, S.shape[1])
    i = int(np.argmin(f))
    ground = set(args.ground.split(",")) if args.ground else set()
    Y = y_of(S[i], z0).real
    res = {"frequency_hz": float(f[i]), "ports": {}}
    for a, na in enumerate(names):
        # resistance to reference with all other ports open: invert the conductance matrix restricted to ports
        # that have a DC path; a floating port shows a conductance near zero.
        g_short = Y[a, a]  # others shorted
        r_short = 1 / g_short if g_short > 1e-9 else float("inf")
        res["ports"][na] = {"R_to_ref_others_shorted_ohm": r_short}
    try:
        Zdc = np.linalg.inv(Y)
        for a, na in enumerate(names):
            res["ports"][na]["R_to_ref_others_open_ohm"] = float(Zdc[a, a])
    except np.linalg.LinAlgError:
        res["note"] = "conductance matrix singular: at least one port has no DC path to the reference (floating signal port)"
    for na in ground:
        r = res["ports"][na]["R_to_ref_others_shorted_ohm"]
        res["ports"][na]["ground_port_check"] = "pass" if r < args.max_ohm else "FAIL"
    emit(args, res, lambda: [print(f"DC point {f[i]:g} Hz"), *[print(f"  {k:10s} " + "  ".join(f"{a}={b:.4g}" if isinstance(b, float) else f"{a}={b}" for a, b in v.items())) for k, v in res["ports"].items()], res.get("note") and print("  " + res["note"])])


# ---------------------------------------------------------------------------------------------- netlist


def spectre_statements(text):
    joined = re.sub(r"\\\n\s*", " ", text)
    return [l.rstrip() for l in joined.splitlines()]


def parse_subckts(text):
    lines = spectre_statements(text)
    subs, cur, body = {}, None, []
    for l in lines:
        m = re.match(r"^\s*subckt\s+(\S+)\s+(.*)$", l)
        if m:
            cur, pins, body = m[1], m[2].split(), []
            subs[cur] = {"pins": pins, "instances": []}
            continue
        if re.match(r"^\s*ends\b", l):
            cur = None
            continue
        if cur is None:
            continue
        m = re.match(r"^\s*(\S+)\s*\(([^)]*)\)\s*(\S+)", l)
        if m:
            subs[cur]["instances"].append({"name": m[1], "nodes": m[2].split(), "master": m[3]})
    return subs


def cmd_netlist(args):
    text = Path(args.netlist).read_text()
    subs = parse_subckts(text)
    masters = args.master.split(",")
    gterms = set(args.ground_terminals.split(",")) if args.ground_terminals else set()
    global_gnd = set(args.global_ground.split(","))
    out = []
    for parent, sub in subs.items():
        nets = {}
        for inst in sub["instances"]:
            for k, node in enumerate(inst["nodes"]):
                nets.setdefault(node, []).append((inst["name"], inst["master"], k))
        for inst in sub["instances"]:
            if inst["master"] not in masters:
                continue
            pins = subs.get(inst["master"], {}).get("pins") or [f"t{k}" for k in range(len(inst["nodes"]))]
            rec = {"parent": parent, "instance": inst["name"], "master": inst["master"], "terminals": {}}
            for pin, node in zip(pins, inst["nodes"]):
                others = []
                for name, master, k in nets.get(node, []):
                    if name == inst["name"]:
                        continue
                    mp = subs.get(master, {}).get("pins")
                    others.append(f"{name}.{mp[k] if mp and k < len(mp) else k} ({master})")
                is_parent_pin = node in sub["pins"]
                flags = []
                if pin != args.ref_terminal and re.match(args.ground_regex, pin, re.I):
                    flags.append(f"local ground pin on the wrapper: the one-ground rule allows only {args.ref_terminal}; "
                                 "join this terminal to G_REF inside the wrapper")
                if pin in gterms:
                    if node in global_gnd:
                        flags.append("ground port wired straight to global ground: port is shorted, the model's ground metal does nothing")
                    if not others and not is_parent_pin:
                        flags.append("ground port connects to nothing: open port, no current enters the model here")
                    model_ground = [o for o in others if re.search(r"\.(G_[A-Z0-9_]+)\b", o) and not o.endswith(f"({inst['master']})")]
                    if model_ground:
                        flags.append("ground net also enters another model's ground port: check that the two models do not both contain the same metal")
                    shorts = [o for o in others if re.search(r"\((resistor|inductor)\)", o)]
                    if shorts:
                        flags.append("ground net has a resistor/inductor to elsewhere: confirm it is intended (an r=0 tie defeats the port)")
                if args.ref_terminal and pin == args.ref_terminal and node not in global_gnd and not is_parent_pin:
                    flags.append("reference is not on the common ground net")
                rec["terminals"][pin] = {"net": node, "parent_pin": is_parent_pin, "also_connects": others, "flags": flags}
            out.append(rec)
    emit(args, out, lambda: print_netlist(out))


def print_netlist(out):
    for rec in out:
        print(f"== {rec['parent']}: {rec['instance']} ({rec['master']})")
        for pin, t in rec["terminals"].items():
            print(f"  {pin:8s} -> {t['net']}{' [parent pin]' if t['parent_pin'] else ''}: {', '.join(t['also_connects']) or '-'}")
            for fl in t["flags"]:
                print(f"           ! {fl}")


def cmd_log(args):
    text = Path(args.log).read_text(errors="replace").splitlines()
    keys = ["warning", "access", "internal", "no port", "not found", "disconnected", "floating", "short"]
    hits = [l for l in text if any(k in l.lower() for k in keys) and "--extended-warnings" not in l]
    ports = sorted({l for l in text if l.startswith("Ports:")}, key=len)[:1]
    out = {"ports_line": ports, "messages": hits}
    emit(args, out, lambda: [print(*ports), print(f"{len(hits)} warning-like lines"), *[print("  " + h) for h in hits[:50]]])


def cmd_pins(args):
    """Pre-extraction review of the ports in vdraw layout data ("pins") or an OA readback ("terms", "bbox")."""
    d = json.loads(Path(args.layout).read_text())
    pins = []
    for p in d.get("pins") or []:
        pins.append({"net": p["net"], "layer": p.get("layer"), "box": p["box"], "access": p.get("access")})
    for t in d.get("terms") or []:
        for fig in t.get("figs", []):
            pins.append({"net": t["name"], "layer": fig.get("layer"), "box": fig["box"], "access": None})
    bbox = d.get("bbox")
    gpat = re.compile(args.ground_regex, re.I)
    ground = [p for p in pins if gpat.search(p["net"])]
    out = {"pins": [], "summary": []}
    for p in pins:
        (x0, y0), (x1, y1) = p["box"]
        w, h = x1 - x0, y1 - y0
        flags = []
        if not p["access"]:
            flags.append("no access direction: EMX may treat it as an internal pin")
        if min(w, h) > 0.15 and max(w, h) / max(min(w, h), 1e-9) < 3:
            flags.append(f"small square pin {w:.2f}x{h:.2f} um: a point port, not an edge port")
        if bbox:
            (bx0, by0), (bx1, by1) = bbox
            on_edge = min(abs(x0 - bx0), abs(x1 - bx1), abs(y0 - by0), abs(y1 - by1)) < 0.2
            if gpat.search(p["net"]) and not on_edge:
                flags.append("ground pin inside the cell, not on its boundary")
        out["pins"].append({**p, "ground": bool(gpat.search(p["net"])), "flags": flags})
    if not ground:
        out["summary"].append("no ground pin: the extraction has no reference on the ground metal")
    refs = [p for p in ground if p["net"] == args.reference]
    if ground and not refs:
        out["summary"].append(f"no pin named {args.reference}: name the boundary reference {args.reference}")
    if len(refs) == 1:
        (x0, y0), (x1, y1) = refs[0]["box"]
        out["summary"].append(f"reference '{args.reference}' is one {x1 - x0:.2f}x{y1 - y0:.2f} um pin: all return current flows "
                              "to one point; cover the boundary edges where the ground continues")
    others = sorted({p["net"] for p in ground if p["net"] != args.reference})
    if others:
        out["summary"].append(f"other ground contacts {others}: allowed in the extraction, but the wrapper joins them to "
                              f"{args.reference} (one-ground rule)")
    emit(args, out, lambda: [*[print(f"  {p['net']:14s} {p['layer'] or '':4s} {p['box']} access={p['access']}" + "".join(f"\n      ! {f}" for f in p["flags"])) for p in out["pins"]], *[print("SUMMARY: " + s) for s in out["summary"]]])


def emit(args, data, printer):
    if args.json:
        print(json.dumps(data, indent=1, default=float))
    else:
        printer()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    m = sp.add_parser("matrix")
    m.add_argument("touchstone")
    m.add_argument("--ports")
    m.add_argument("--freq", default="10e9")
    m.add_argument("--pair", action="append", help="P:N ground pair for CM/DM per-side inductance")
    m.add_argument("--series", action="append", help="A:B series element (other ports shorted)")
    d = sp.add_parser("dc")
    d.add_argument("touchstone")
    d.add_argument("--ports")
    d.add_argument("--ground", help="ports that must have a low-resistance DC path to the reference")
    d.add_argument("--max-ohm", type=float, default=1.0)
    n = sp.add_parser("netlist")
    n.add_argument("netlist")
    n.add_argument("--master", required=True, help="wrapper subckt name(s) holding the n-port, comma separated")
    n.add_argument("--ground-terminals", default="")
    n.add_argument("--ref-terminal", default="G_REF")
    n.add_argument("--global-ground", default="0,GND,gnd!")
    n.add_argument("--ground-regex", default=r"^(G_|GND$|VSS|gnd)")
    lg = sp.add_parser("log")
    lg.add_argument("log")
    pn = sp.add_parser("pins")
    pn.add_argument("layout", help="vdraw layout JSON (pins) or OA readback JSON (terms, bbox)")
    pn.add_argument("--ground-regex", default=r"^(G_|GND|VSS|gnd)")
    pn.add_argument("--reference", default="G_REF")
    for p in (m, d, n, lg, pn):
        p.add_argument("--json", action="store_true")
    args = ap.parse_args()
    {"matrix": cmd_matrix, "dc": cmd_dc, "netlist": cmd_netlist, "log": cmd_log, "pins": cmd_pins}[args.cmd](args)


if __name__ == "__main__":
    main()
