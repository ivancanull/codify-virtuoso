"""Substitution cases are standard deck-experiment cases, checked against the parent deck before anything is written."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from codify_virtuoso.analysis import substitute
from codify_virtuoso.analysis.readers import sha256
from codify_virtuoso.cadence import deck_edit
from codify_virtuoso.cadence.deck_runner import KIND as RUN_KIND
from codify_virtuoso.operations.deck import load_cases


DECK = """simulator lang=spectre
subckt BLOCK (IN OUT GND)
L1 (IN MID) inductor l=30p
R1 (MID OUT) resistor r=5
Q1 (OUT IN GND GND) npn
ends BLOCK
X1 (a b 0) BLOCK
dcOp dc
"""


def parent_run(tmp_path: Path) -> Path:
    run = tmp_path / "parent"
    deck = run / "BASE" / "dc_op" / "netlist" / "input.scs"
    deck.parent.mkdir(parents=True)
    deck.write_text(DECK)
    (run / "manifest.json").write_text(json.dumps({"kind": RUN_KIND, "required_raw_files": {"dc_op": ["dcOp.dc"]},
                                                   "cases": {"BASE": {}}}))
    record = {"status": "completed", "spectre_errors": 0, "raw_psf": str(run / "BASE/dc_op/raw/psf"),
              "rendered_deck": str(deck), "rendered_deck_sha256": sha256(deck)}
    (run / "BASE" / "manifest.json").write_text(json.dumps({"case": "BASE", "parameters": {"VDD": "3.6"},
                                                            "tests": {"dc_op": record}}))
    return run


def render(cases: dict, name: str) -> str:
    return deck_edit.apply_edits(DECK, cases["cases"][name]["edits"])


def test_short_open_ideal_remove_render_as_expected(tmp_path: Path) -> None:
    run = parent_run(tmp_path)
    cases, prov = substitute.build(run, "BASE", ["dc_op"], {
        "SHORT": [{"short": ["IN", "MID"], "in": "BLOCK"}, {"short": ["MID", "GND"], "in": "BLOCK"}],
        "OPEN": [{"open": "R1", "in": "BLOCK"}],
        "IDEAL": [{"ideal": "L1", "in": "BLOCK", "element": "inductor l=28.5p"}],
        "REMOVE": [{"remove": "Q1", "in": "BLOCK"}],
    })
    assert render(cases, "PARENT") == DECK
    assert "RSHORT_0 (IN MID) resistor r=1e-6\nRSHORT_1 (MID GND) resistor r=1e-6\nends BLOCK" in render(cases, "SHORT")
    assert "R1 (MID OUT) resistor r=1e12\n" in render(cases, "OPEN")
    assert "L1 (IN MID) inductor l=28.5p\n" in render(cases, "IDEAL")
    assert "// removed by substitution: Q1\n" in render(cases, "REMOVE")
    assert prov["parent"]["decks"]["dc_op"]["sha256"] == sha256(Path(cases["source"]["decks"]["dc_op"]))


@pytest.mark.parametrize("op", [
    {"short": ["IN", "NOPE"], "in": "BLOCK"},      # unknown node
    {"open": "R9", "in": "BLOCK"},                 # unknown instance
    {"short": ["IN", "MID"], "in": "OTHER"},       # unknown subcircuit
    {"open": "Q1", "in": "BLOCK"},                 # open is for two-terminal instances only
])
def test_unknown_target_is_refused(tmp_path: Path, op: dict) -> None:
    with pytest.raises(ValueError):
        substitute.build(parent_run(tmp_path), "BASE", ["dc_op"], {"BAD": [op]})


def test_written_cases_file_loads_as_a_deck_experiment(tmp_path: Path) -> None:
    run = parent_run(tmp_path)
    cases, prov = substitute.build(run, "BASE", ["dc_op"], {"SHORT": [{"short": ["IN", "MID"], "in": "BLOCK"}]})
    path = substitute.write(tmp_path / "q1", cases, prov)
    loaded = load_cases(path)
    assert set(loaded["cases"]) == {"PARENT", "SHORT"} and loaded["cases"]["SHORT"]["parameters"] == {"VDD": "3.6"}
    with pytest.raises(FileExistsError):
        substitute.write(tmp_path / "q1", cases, prov)


def test_changed_parent_deck_is_refused(tmp_path: Path) -> None:
    run = parent_run(tmp_path)
    (run / "BASE/dc_op/netlist/input.scs").write_text(DECK + "// edited later\n")
    with pytest.raises(ValueError, match="changed"):
        substitute.build(run, "BASE", ["dc_op"], {"SHORT": [{"short": ["IN", "MID"], "in": "BLOCK"}]})


def test_nport_from_touchstone_checks_port_count_and_nodes(tmp_path: Path) -> None:
    run = parent_run(tmp_path)
    ts = tmp_path / "blk.s2p"
    ts.write_text("# GHz S RI R 50\n1 0 0 1 0 1 0 0 0\n")
    cases, _ = substitute.build(run, "BASE", ["dc_op"], {
        "NP": [{"nport": "NP1", "in": "BLOCK", "file": str(ts), "nodes": ["IN", "MID"], "reference": "GND"},
               {"remove": "L1", "in": "BLOCK"}]})
    assert 'NP1 (IN GND MID GND) nport file="{}"\n'.format(ts) in render(cases, "NP")
    with pytest.raises(ValueError):
        substitute.build(run, "BASE", ["dc_op"], {"NP": [{"nport": "NP1", "in": "BLOCK", "file": str(ts),
                                                          "nodes": ["IN"], "reference": "GND"}]})


def test_insert_edit_adds_before_the_subckt_end_only(tmp_path: Path) -> None:
    out = deck_edit.apply_edit(DECK, {"kind": "insert", "subckt": "BLOCK", "text": "C1 (IN GND) capacitor c=1f\n"})
    assert out == DECK.replace("ends BLOCK", "C1 (IN GND) capacitor c=1f\nends BLOCK")
    with pytest.raises(ValueError):
        deck_edit.apply_edit(DECK, {"kind": "insert", "subckt": "NONE", "text": "C1 (a 0) capacitor c=1f\n"})
