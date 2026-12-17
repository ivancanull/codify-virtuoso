"""Substitution tests: change one block of a completed run's exact decks and run the result as a new experiment.

Input: a parent (a completed deck-experiment run and one of its cases), the tests to rerun, and named cases, each a
list of operations. Output: a standard `deck_experiment_cases_v1` file for `codify deck run` (with an unedited
baseline case, so every comparison comes from one run) and a `deck_substitution_v1` provenance file. Every edit is
applied to every parent deck before anything is written; an unknown node, instance or subcircuit is an error.

Operations (`in` names the enclosing subcircuit; omitted = top level):

    {"short": [a, b], "in": S, "r": "1e-6"}            tie two existing nodes with a small resistor
    {"open": X, "in": S}                               two-terminal instance -> resistor r=1e12 on the same nodes
    {"ideal": X, "in": S, "element": "inductor l=28.5p"}   instance -> the given element on the same nodes
    {"remove": X, "in": S}                             instance -> a comment line
    {"swap": NAME, "file": PATH}                       subckt NAME -> the subckt NAME found in PATH
    {"nport": NAME, "in": S, "file": PATH, "nodes": [...] | {port: node}, "reference": NODE, "options": "interp=linear"}
                                                       add an n-port from a Touchstone file or an EMX raw run folder
    {"edit": {...}}                                    any codify deck edit, verbatim
"""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any

from ..cadence import deck_edit
from ..cadence.deck_runner import KIND as RUN_KIND
from .readers import deck_case, read_emx, read_touchstone, sha256


CASES_KIND = "deck_experiment_cases_v1"
SUBSTITUTION_KIND = "deck_substitution_v1"
BASELINE = "PARENT"


# ------------------------------------------------------------------------------------------------ deck facts

def _scope_statements(text: str, subckt: str | None) -> list[deck_edit.Statement]:
    items = deck_edit.statements(text)
    if subckt is not None and not any(i.first_token == "subckt" and i.text.split()[1] == subckt for i in items):
        raise ValueError("no subckt {} in the parent deck".format(subckt))
    return [i for i in items if i.subckt == subckt]


def _terminals(statement_text: str) -> list[str]:
    match = re.search(r"\(([^)]*)\)", statement_text)
    return match.group(1).split() if match else []


def nodes(text: str, subckt: str | None) -> set[str]:
    """Every node named in a scope: instance terminals plus, for a subcircuit, its ports."""
    found: set[str] = set()
    for item in _scope_statements(text, subckt):
        if item.first_token in ("subckt", "ends", "parameters", "//") or item.first_token.startswith("//"):
            continue
        found.update(_terminals(item.text))
    if subckt is not None:
        header = next(i for i in deck_edit.statements(text) if i.first_token == "subckt" and i.text.split()[1] == subckt)
        found.update(re.sub(r"[()\\]", " ", " ".join(header.text.split()[2:])).split())
    return found


def _instance(text: str, name: str, subckt: str | None) -> list[str]:
    statement = deck_edit.find_statement(text, name, subckt=subckt)
    terminals = _terminals(statement.text)
    if not terminals:
        raise ValueError("instance {} has no terminal list".format(name))
    return terminals


def _subckt_text(path: Path, name: str) -> str:
    text = Path(path).read_text()
    match = re.search(r"^subckt {} .*?^ends {}[ \t]*\n".format(re.escape(name), re.escape(name)), text, re.M | re.S)
    if not match:
        raise ValueError("{} holds no 'subckt {} ... ends {}' block".format(path, name, name))
    return match.group()


# ------------------------------------------------------------------------------------------------ operations

def to_edits(op: dict[str, Any], text: str, counter: dict[str, int], files: dict[str, str]) -> list[dict[str, Any]]:
    """One operation -> codify deck edits, checked against the parent deck `text`."""
    scope = op.get("in")

    if "short" in op:
        a, b = op["short"]
        known = nodes(text, scope)
        missing = [n for n in (a, b) if n not in known]
        if missing:
            raise ValueError("short: node(s) {} not in {}".format(missing, scope or "top level"))
        k = counter["short"]
        counter["short"] += 1
        line = "RSHORT_{} ({} {}) resistor r={}\n".format(k, a, b, op.get("r", "1e-6"))
        return [{"kind": "insert", "text": line, **({"subckt": scope} if scope else {})}]

    if "open" in op or "ideal" in op or "remove" in op:
        key = next(k for k in ("open", "ideal", "remove") if k in op)
        name = op[key]
        terminals = _instance(text, name, scope)
        if key == "remove":
            new = "// removed by substitution: {}\n".format(name)
        elif key == "open":
            if len(terminals) != 2:
                raise ValueError("open: {} has {} terminals; open only two-terminal instances".format(name, len(terminals)))
            new = "{} ({}) resistor r=1e12\n".format(name, " ".join(terminals))
        else:
            new = "{} ({}) {}\n".format(name, " ".join(terminals), op["element"].strip())
        return [{"kind": "replace_statement", "first_token": name, "text": new, **({"subckt": scope} if scope else {})}]

    if "swap" in op:
        path = Path(op["file"])
        files[str(path)] = sha256(path)
        return [{"kind": "subckt", "name": op["swap"], "text": _subckt_text(path, op["swap"])}]

    if "nport" in op:
        path = Path(op["file"])
        network = read_emx(path) if path.is_dir() else read_touchstone(path)
        touchstone = next(path.glob("network.s*p")) if path.is_dir() else path
        files[str(touchstone)] = sha256(touchstone)
        given = op["nodes"]
        if isinstance(given, dict):
            missing = [p for p in network.ports if p not in given]
            extra = [p for p in given if p not in network.ports]
            if missing or extra:
                raise ValueError("nport {}: ports missing {} / unknown {}".format(op["nport"], missing, extra))
            given = [given[p] for p in network.ports]
        if len(given) != network.n:
            raise ValueError("nport {}: {} nodes for a {}-port".format(op["nport"], len(given), network.n))
        known = nodes(text, scope)
        missing = [n for n in [*given, op["reference"]] if n not in known]
        if missing:
            raise ValueError("nport {}: node(s) {} not in {}".format(op["nport"], missing, scope or "top level"))
        terminals = " ".join("{} {}".format(n, op["reference"]) for n in given)
        options = (" " + op["options"].strip()) if op.get("options") else ""
        line = '{} ({}) nport file="{}"{}\n'.format(op["nport"], terminals, touchstone, options)
        return [{"kind": "insert", "text": line, **({"subckt": scope} if scope else {})}]

    if "edit" in op:
        return [dict(op["edit"])]

    raise ValueError("unknown substitution operation: {}".format(sorted(op)))


# ------------------------------------------------------------------------------------------------ build and write

def build(parent_run: Path, parent_case: str, tests: list[str], cases: dict[str, list[dict[str, Any]]],
          ) -> tuple[dict[str, Any], dict[str, Any]]:
    """(cases file, provenance) for the substitution cases plus the unedited baseline."""
    parent_run = Path(parent_run)
    run = json.loads((parent_run / "manifest.json").read_text())
    if run.get("kind") != RUN_KIND:
        raise ValueError("{} is not a deck-experiment run".format(parent_run))
    if BASELINE in cases:
        raise ValueError("case name {} is reserved for the unedited parent".format(BASELINE))
    case_manifest = json.loads((parent_run / parent_case / "manifest.json").read_text())

    decks, texts, required = {}, {}, {}
    for test in tests:
        record = deck_case(parent_run, parent_case, test)
        decks[test] = record["rendered_deck"]
        texts[test] = Path(record["rendered_deck"]).read_text()
        required[test] = run["required_raw_files"][test]

    files: dict[str, str] = {}
    out_cases = {BASELINE: {"tests": list(tests), "edits": [], "parameters": case_manifest.get("parameters", {})}}
    for name, ops in cases.items():
        reference = texts[tests[0]]
        counter = {"short": 0}
        edits = [edit for op in ops for edit in to_edits(op, reference, counter, files)]
        for test in tests:                         # every edit must apply exactly to every parent deck
            deck_edit.apply_edits(texts[test], edits)
        out_cases[name] = {"tests": list(tests), "edits": edits, "parameters": case_manifest.get("parameters", {})}

    cases_file = {"kind": CASES_KIND, "source": {"decks": decks, "required_raw_files": required}, "cases": out_cases}
    provenance = {"kind": SUBSTITUTION_KIND, "parent": {"run_root": str(parent_run), "case": parent_case,
                  "decks": {t: {"path": decks[t], "sha256": sha256(Path(decks[t]))} for t in tests}},
                  "baseline_case": BASELINE, "operations": cases, "files": files}
    return cases_file, provenance


def write(out_dir: Path, cases_file: dict[str, Any], provenance: dict[str, Any]) -> Path:
    """Write cases.json and substitution.json into a new folder; never overwrite. Returns the cases.json path."""
    out_dir = Path(out_dir)
    if out_dir.exists():
        raise FileExistsError("substitution folder exists; a new question takes a new folder: {}".format(out_dir))
    out_dir.mkdir(parents=True)
    (out_dir / "cases.json").write_text(json.dumps(cases_file, indent=2) + "\n")
    (out_dir / "substitution.json").write_text(json.dumps(provenance, indent=2) + "\n")
    return out_dir / "cases.json"
