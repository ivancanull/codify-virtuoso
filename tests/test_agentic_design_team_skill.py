"""Keep the agentic-design-team skill routed, complete and free of site paths."""

from __future__ import annotations

import json
import re
from pathlib import Path

from _private_patterns import GENERIC, private_patterns

ROOT = Path(__file__).parents[1]
SKILL = ROOT / ".agents/skills/simulation/agentic-design-team"


def test_skill_is_routed_and_uses_no_site_paths() -> None:
    routed = (ROOT / "README.md", ROOT / ".agents/skills/core/codify-virtuoso/SKILL.md")
    assert all("agentic-design-team" in path.read_text(encoding="utf-8") for path in routed)
    files = [SKILL / "SKILL.md", SKILL / "agents/openai.yaml", *(SKILL / "references").glob("*.md")]
    assert {p.name for p in (SKILL / "references").glob("*.md")} == {"roles.md", "task-layout.md", "lessons.md"}
    for path in files:
        content = path.read_text(encoding="utf-8")
        assert "/home/" not in content and not any(p.lower() in content.lower() for p in private_patterns()), path


def test_every_round_role_has_a_prompt_section() -> None:
    roles = (SKILL / "references/roles.md").read_text(encoding="utf-8")
    for role in ("Objective arbiter", "Strategist", "Proposer and simulator", "Judge", "Explorer", "Verification", "Coordinator"):
        assert f"## {role}" in roles, role


def test_task_layout_json_examples_parse() -> None:
    content = (SKILL / "references/task-layout.md").read_text(encoding="utf-8")
    examples = re.findall(r"```json\n(.*?)\n```", content, re.DOTALL)
    assert len(examples) == 2
    space, proposals = (json.loads(e) for e in examples)
    assert space["kind"] == "agentic_design_space_v1" and "frozen" in space
    assert all({"id", "genes", "why"} <= set(d) for d in proposals["designs"])
