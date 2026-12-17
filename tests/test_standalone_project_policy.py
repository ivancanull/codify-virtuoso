"""Keep future-project guidance separate from the grandfathered GF9 corpus."""

from pathlib import Path


ROOT = Path(__file__).parents[1]


def test_codify_skill_requires_a_standalone_project_root() -> None:
    skill = (ROOT / ".agents/skills/core/codify-core/SKILL.md").read_text()
    storage = (ROOT / ".agents/skills/core/codify-core/references/storage-layout.md").read_text()

    assert "storage layout" in skill
    assert "Each new design or reconstruction receives its own direct child" in storage


def test_initialization_defers_optional_runtime_directories() -> None:
    skill = (ROOT / ".agents/skills/core/codify-core/SKILL.md").read_text()
    storage = (ROOT / ".agents/skills/core/codify-core/references/storage-layout.md").read_text()
    agents = (ROOT / "AGENTS.md").read_text()

    assert "storage layout" in skill
    assert "do not pre-create `private/`, `evidence/`, or `manifests/`" in storage
    assert "authorized bootstrap" in storage
    assert "do not create `private/`, `evidence/`, or\n`manifests/` preemptively" in agents


def test_repository_does_not_own_a_research_corpus() -> None:
    assert not (ROOT / "research").exists()
