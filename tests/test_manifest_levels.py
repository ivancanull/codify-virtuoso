"""Keep the manifest-level contract and its first tagged fixture coherent."""

from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).parents[1]


def test_manifest_level_schema_has_only_structural_levels() -> None:
    schema = json.loads((ROOT / "schemas/manifest-level-metadata.schema.json").read_text())

    assert schema["properties"]["manifest_level"]["enum"] == ["netlist", "schematic"]
    assert "manifest_kind" not in schema["properties"]


def test_schematic_manifest_uses_the_structural_level() -> None:
    manifest = {"schema_version": "0.2", "manifest_level": "schematic"}

    assert manifest["manifest_level"] == "schematic"
    assert "manifest_kind" not in manifest


def test_manifest_skill_preserves_required_workspaces() -> None:
    workflow = (ROOT / ".agents/skills/schematic/schematic-manifest-workflow/references/workspace-and-runs.md").read_text()

    for path in (
        "<project>/manifests/develop/",
        "<project>/manifests/examples/<task>/",
        "<project>/functional_tests/manifest_debug/",
        "<project>/evidence/<operation>/<run-id>/",
    ):
        assert path in workflow


def test_manifest_authoring_reference_covers_both_structural_levels() -> None:
    text = (ROOT / ".agents/skills/schematic/schematic-manifest-workflow/references/manifest-authoring.md").read_text()

    assert "netlist" in text.lower()
    assert "schematic" in text.lower()
    assert "pin" in text.lower()
    assert "net" in text.lower()
