"""Keep the deck-experiment skill routed, placeholder-safe, and in step with the edit kinds and cases-file contract."""

from __future__ import annotations

import json
from pathlib import Path

from _private_patterns import GENERIC, private_patterns
import re

import pytest

from codify_virtuoso.cadence.deck_edit import EDIT_KINDS
from codify_virtuoso.operations import deck as deck_operations


ROOT = Path(__file__).parents[1]
SKILL = ROOT / ".agents/skills/simulation/deck-experiment-workflow"
REFERENCES = SKILL / "references"


def _json_example(name: str) -> dict:
    content = (REFERENCES / name).read_text(encoding="utf-8")
    match = re.search(r"```json\n(.*?)\n```", content, re.DOTALL)
    assert match is not None, name
    return json.loads(match.group(1))


def test_skill_is_routed_and_uses_no_site_paths() -> None:
    name = "deck-experiment-workflow"
    routed = (ROOT / "README.md", ROOT / ".agents/skills/core/codify-virtuoso/SKILL.md")
    assert all(name in path.read_text(encoding="utf-8") for path in routed)
    files = [SKILL / "SKILL.md", SKILL / "agents/openai.yaml", *REFERENCES.glob("*.md")]
    assert {p.name for p in REFERENCES.glob("*.md")} == {"deck-edits.md", "running.md", "readout.md", "reporting.md"}
    content = "\n".join(path.read_text(encoding="utf-8") for path in files)
    assert "/home/" not in content and not any(p.lower() in content.lower() for p in private_patterns())
    for reference in ("deck-edits.md", "running.md", "readout.md", "reporting.md"):
        assert "references/{}".format(reference) in (SKILL / "SKILL.md").read_text(encoding="utf-8")


def test_documented_edit_kinds_match_the_implementation() -> None:
    table = (REFERENCES / "deck-edits.md").read_text(encoding="utf-8")
    documented = set(re.findall(r"^\| `([a-z_]+)` \|", table, re.MULTILINE)) - {"kind"}   # the table's header row
    assert documented == set(EDIT_KINDS)


def test_documented_cases_file_is_accepted_by_the_cli_loader(tmp_path: Path) -> None:
    example = _json_example("deck-edits.md")
    assert set(example) == {"kind", "source", "cases"}
    path = tmp_path / "cases.json"
    path.write_text(json.dumps(example), encoding="utf-8")
    loader = deck_operations
    loaded = loader.load_cases(path)
    assert set(loaded["cases"]) == {"nominal_27C", "slow_125C"}
    for item in loaded["cases"].values():
        assert set(item) <= {"tests", "edits", "parameters"}
    for edit in loaded["cases"]["slow_125C"]["edits"]:
        assert edit["kind"] in EDIT_KINDS

    example["cases"]["bad"] = {"tests": ["hb_diff"], "edits": []}
    path.write_text(json.dumps(example), encoding="utf-8")
    with pytest.raises(ValueError, match="without a source deck"):
        loader.load_cases(path)


def test_an_edit_may_be_restricted_to_some_tests_of_its_case(tmp_path: Path) -> None:
    loader = deck_operations
    texts = {"dc_op": "parameters VDD=1.0\n", "hb_diff": "parameters VDD=1.0\nsweephb sweep param=Pin start=-30 stop=2 step=1 {\n"}
    item = {"tests": ["dc_op", "hb_diff"],
            "edits": [{"kind": "parameters", "values": {"VDD": "1.2"}},
                      {"kind": "statement", "first_token": "sweephb", "values": {"step": "0.25"}, "tests": ["hb_diff"]}]}
    decks = loader.case_decks(texts, item)
    assert decks["dc_op"] == "parameters VDD=1.2\n"
    assert "step=0.25" in decks["hb_diff"] and "VDD=1.2" in decks["hb_diff"]
    with pytest.raises(ValueError, match="found 0"):   # without the restriction the sweep edit is refused on the DC deck
        loader.case_decks(texts, {"tests": ["dc_op"], "edits": [{"kind": "statement", "first_token": "sweephb", "values": {"step": "0.25"}}]})

    example = _json_example("deck-edits.md")
    example["cases"]["nominal_27C"]["edits"] = [{"kind": "parameters", "values": {}, "tests": ["hb_diff"]}]
    path = tmp_path / "cases.json"
    path.write_text(json.dumps(example), encoding="utf-8")
    with pytest.raises(ValueError, match="nonempty subset"):
        loader.load_cases(path)
