"""Verify the stable boundary between reusable code and user-owned projects."""

from __future__ import annotations

from pathlib import Path

from _private_patterns import GENERIC, private_patterns


ROOT = Path(__file__).parents[1]
SKILLS = ROOT / ".agents/skills"


CANONICAL_SKILLS = {
    "core/codify-core",
    "core/codify-virtuoso",
    "workspace/workspace-bootstrap",
    "schematic/schematic-manifest-workflow",
    "simulation/dc-manifest-workflow",
    "simulation/ac-manifest-workflow",
    "simulation/ac-dual-manifest-workflow",
    "simulation/sp-manifest-workflow",
    "simulation/hb-manifest-workflow",
    "simulation/spectre-psf-parser-spec-workflow",
    "maestro/maestro-manifest-workflow",
    "technology/pdk-inventory-catalog",
    "oa/foreign-oa-readonly",
    "release/release-package",
}


def test_root_keeps_implementation_and_has_no_design_corpus() -> None:
    for path in (
        ROOT / "src/codify_virtuoso",
        ROOT / "src/codify_virtuoso/workspace",
        ROOT / "scripts",
        ROOT / "schemas",
        ROOT / "tests",
        *(SKILLS / skill for skill in CANONICAL_SKILLS),
    ):
        assert path.exists(), path

    for name in ("config", "manifests", "functional_tests", "evidence"):
        assert not (ROOT / name).exists(), name


def test_nested_skill_hierarchy_is_complete_without_flat_aliases() -> None:
    assert {path.relative_to(SKILLS).as_posix() for path in SKILLS.glob("*/") if path.is_dir()} == {
        "core",
        "workspace",
        "schematic",
        "simulation",
        "maestro",
        "technology",
        "oa",
        "release",
        "layout",
    }
    assert all((SKILLS / skill / "SKILL.md").is_file() for skill in CANONICAL_SKILLS)
    assert not any((SKILLS / name).exists() for name in (
        "codify-virtuoso",
        "workspace-bootstrap",
        "schematic-manifest-workflow",
        "foreign-oa-readonly",
        "release-package",
    ))


def test_core_and_domain_skill_assets_are_complete() -> None:
    bundle = SKILLS / "core/codify-core"
    expected = {
        "SKILL.md",
        "agents/openai.yaml",
        "references/extend-existing-project.md",
        "references/provenance-and-verification.md",
        "references/reconstruct-from-oa.md",
        "references/script-ownership.md",
        "references/storage-layout.md",
        "scripts/check_storage_layout.py",
        "scripts/tests/test_check_storage_layout.py",
    }
    observed = {path.relative_to(bundle).as_posix() for path in bundle.rglob("*") if path.is_file()}
    assert expected <= observed
    assert (SKILLS / "maestro/maestro-manifest-workflow/references/maestro-manifest-workflow.md").is_file()
    pdk = SKILLS / "technology/pdk-inventory-catalog"
    assert (pdk / "references/pdk-inventory-and-device-catalog.md").is_file()
    assert (pdk / "scripts/scan_pdk_library.py").is_file()
    assert (pdk / "scripts/tests/test_scan_pdk_library.py").is_file()
    for skill in ("dc-manifest-workflow", "ac-manifest-workflow", "sp-manifest-workflow",
                  "hb-manifest-workflow"):
        root = SKILLS / "simulation" / skill
        assert (root / "agents/openai.yaml").is_file()
        assert any((root / "references").glob("*.md"))
    parser_skill = SKILLS / "simulation/spectre-psf-parser-spec-workflow"
    assert (parser_skill / "agents/openai.yaml").is_file()
    assert {path.name for path in (parser_skill / "references").glob("*.md")} == {
        "parser-extraction-lifecycle.md",
        "dc-parser-spec.md",
        "ac-transfer-parser-spec.md",
        "sp-parser-spec.md",
        "hb-parser-spec.md",
    }


def test_workspace_bootstrap_uses_codify_init_without_site_values() -> None:
    skill = SKILLS / "workspace/workspace-bootstrap"
    assert not (skill / "assets").exists()
    text = (skill / "SKILL.md").read_text()
    assert "codify workspace init" in text and "config/project.toml" in text and "user_defined" not in text
    content = "\n".join(path.read_text() for path in (ROOT / "README.md", skill / "SKILL.md"))
    for value in (*GENERIC, *private_patterns()):
        assert value.lower() not in content.lower()
    assert "private/" in (ROOT / ".gitignore").read_text()


def test_reusable_setup_documents_use_safe_placeholders_only() -> None:
    paths = (
        ROOT / "README.md",
        SKILLS / "workspace/workspace-bootstrap/SKILL.md",
        SKILLS / "core/codify-virtuoso/SKILL.md",
        SKILLS / "core/codify-core/references/storage-layout.md",
    )
    content = "\n".join(path.read_text(encoding="utf-8") for path in paths)
    for value in private_patterns():
        assert value.lower() not in content.lower()
    assert "/absolute/path/to/" in content
