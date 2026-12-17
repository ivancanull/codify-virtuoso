"""Deck edits match exactly once, respect subcircuit scope, and refuse ambiguity."""

from __future__ import annotations

import pytest

from codify_virtuoso.cadence import deck_edit


DECK = """// Generated for: spectre
simulator lang=spectre
global 0
include "models/main.scs"
include "models/corners.scs" section=tt
parameters temperature=27 VDD=1.0 \\
    VBIAS=1.0 IREF=100u
subckt BIAS (IO VDD VSS)
parameters Le=4u Mul=1
Q0 (VB VB VSS VSS) npn area=1 \\
        m=1
I0 (VDD VB) isource dc=IREF type=dc
ends BIAS
subckt STAGE (IN OUT VDD)
parameters Le=4u Mul=1
IG (OUT VDD 0) BIAS
ends STAGE
X1 (a b VDD) STAGE
sweephb sweep param=pin start=-30 stop=2 step=1 {
hb hb fund=100G maxharms=[5]
}
simulatorOptions options reltol=1e-3 temp=27 tnom=27 pivrel=1e-3
+ maxnotes=5
"""


def test_statements_follow_backslash_and_plus_continuations_and_subckt_scope() -> None:
    items = deck_edit.statements(DECK)
    by_token = {}
    for item in items:
        by_token.setdefault(item.first_token, []).append(item)
    assert [s.subckt for s in by_token["parameters"]] == [None, "BIAS", "STAGE"]
    assert by_token["Q0"][0].subckt == "BIAS" and by_token["Q0"][0].text.count("\n") == 2
    assert by_token["simulatorOptions"][0].text.endswith("+ maxnotes=5\n")
    assert "".join(s.text for s in items) == DECK


def test_set_parameters_touches_only_the_top_level_statement() -> None:
    out = deck_edit.set_parameters(DECK, {"VBIAS": "2.60", "temperature": "125"})
    assert "VBIAS=2.60" in out and "temperature=125" in out
    assert out.count("Le=4u") == 2   # subckt-level parameters untouched
    with pytest.raises(ValueError, match="variable Le is declared on 0 top-level"):
        deck_edit.set_parameters(DECK, {"Le": "5u"})


def test_set_parameters_picks_the_top_level_statement_that_declares_each_variable() -> None:
    """A fixture's own top-level parameters statement beside the testbench's: each variable has exactly one owner."""
    two = DECK.replace("subckt BIAS", "parameters Lx=1u Wy=2u\nsubckt BIAS", 1)
    out = deck_edit.set_parameters(two, {"temperature": "125", "Lx": "300u"})
    assert "temperature=125" in out and "parameters Lx=300u Wy=2u" in out
    assert deck_edit.apply_corner(two, section="ss", temperature=125).count("temperature=125") == 1
    dup = two.replace("Lx=1u", "Lx=1u VDD=1.0", 1)
    with pytest.raises(ValueError, match="variable VDD is declared on 2 top-level"):
        deck_edit.set_parameters(dup, {"VDD": "3.3"})


def test_statement_values_need_scope_and_exactly_one_match() -> None:
    out = deck_edit.set_statement_values(DECK, "I0", {"dc": "6.0e-4"}, subckt="BIAS")
    assert "I0 (VDD VB) isource dc=6.0e-4 type=dc" in out
    with pytest.raises(ValueError, match="found 0"):
        deck_edit.set_statement_values(DECK, "I0", {"dc": "6.0e-4"})   # top level has no I0
    with pytest.raises(ValueError, match="found 3"):
        deck_edit.find_statement(DECK + "parameters x=1\nparameters y=2\n", "parameters")
    with pytest.raises(ValueError, match="found 2"):
        deck_edit.find_statement(DECK, "include")
    assert deck_edit.find_statement(DECK, "include", contains="corners").text.endswith("section=tt\n")
    out = deck_edit.set_statement_values(DECK, "Q0", {"area": "2"}, subckt="BIAS")
    assert "area=2" in out and "m=1" in out


def test_apply_corner_makes_exactly_the_three_maestro_edits() -> None:
    out = deck_edit.apply_corner(DECK, section="ss", temperature=125)
    changed = [(a, b) for a, b in zip(DECK.splitlines(), out.splitlines()) if a != b]
    assert len(changed) == 3
    assert 'section=ss' in changed[0][1]
    assert "temperature=125" in changed[1][1]
    assert "temp=125 tnom=27" in changed[2][1]


def test_replace_subckt_and_text_are_exactly_once() -> None:
    new = "subckt BIAS (IO VDD VSS)\nR0 (IO VSS) resistor r=1k\nends BIAS\n"
    out = deck_edit.replace_subckt(DECK, "BIAS", new)
    assert "isource" not in out and "R0 (IO VSS) resistor r=1k" in out and "subckt STAGE" in out
    with pytest.raises(ValueError, match="exactly one subckt"):
        deck_edit.replace_subckt(DECK, "NOPE", "subckt NOPE ()\nends NOPE\n")
    with pytest.raises(ValueError, match="appears 2 times"):
        deck_edit.replace_text(DECK, "parameters Le=4u Mul=1", "parameters Le=5u Mul=1")
    assert "maxharms=[9]" in deck_edit.replace_text(DECK, "maxharms=[5]", "maxharms=[9]")


def test_apply_edits_dispatches_declared_kinds_and_refuses_stray_fields() -> None:
    edits = [{"kind": "corner", "section": "ff", "temperature": 0},
             {"kind": "parameters", "values": {"IREF": "200u"}},
             {"kind": "statement", "first_token": "sweephb", "values": {"stop": "-2", "step": "0.25"}},
             {"kind": "text", "old": "maxharms=[5]", "new": "maxharms=[9]"}]
    out = deck_edit.apply_edits(DECK, edits)
    assert "IREF=200u" in out and "start=-30 stop=-2 step=0.25" in out and "temp=0 tnom=27" in out
    with pytest.raises(ValueError, match="unknown edit kind"):
        deck_edit.apply_edit(DECK, {"kind": "regex", "pattern": "x"})
    with pytest.raises(ValueError, match="takes"):
        deck_edit.apply_edit(DECK, {"kind": "parameters", "values": {}, "extra": 1})
    assert set(deck_edit.EDIT_KINDS) == {"corner", "parameters", "statement", "replace_statement", "subckt", "insert", "text"}
