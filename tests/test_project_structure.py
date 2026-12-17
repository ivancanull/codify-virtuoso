from __future__ import annotations

from pathlib import Path

from _private_patterns import GENERIC, private_patterns


ROOT = Path(__file__).parents[1]


def test_repository_contains_reusable_implementation_only() -> None:
    for path in (ROOT / "config", ROOT / "manifests", ROOT / "functional_tests", ROOT / "evidence", ROOT / "research"):
        assert not path.exists(), path


def test_scripts_are_grouped_by_workflow_role() -> None:
    expected = {
        "manifest/validate_netlist_manifest.py",
        "maestro/export_batch_spectre_scs.py",
        "maestro/export_saved_maestro_results.py",
        "maestro/render_ocean_from_maestro_manifest.py",
            "maestro/load_maestro_coordinate.py",
            "maestro/run_maestro_coordinate.py",
            "maestro/run_ocean_script.py",
            "maestro/sync_saved_maestro_parametric_sweeps.py",
        "read/capture_library_inventory.py",
        "read/read_foreign_oa_schematic.py",
            "read/read_schematic_geometry.py",
            "read/export_symbol_geometry.py",
            "read/read_device.py",
        "render/verify_schematic_netlist.py",
        "render/generate_symbol_from_schematic.py",
            "read/compare_schematic_pair.py",
            "placement/place_schematic.py",
        "run/create_run.py",
            "run/run_emx.py",
            "spectre/parse_ac_transfer_psf.py",
            "spectre/parse_dc_psf.py",
            "spectre/parse_hb_psf.py",
            "spectre/parse_sp_psf.py",
        "workspace/create_oa_library.py",
        "workspace/configure_bridge_environment.py",
        "workspace/create_vdraw_project.py",
        "debug/diagnose_netlist.py",
        "debug/discover_schematic_check_api.py",
        "debug/inspect_terminal_directions.py",
        "debug/inspect_terminal_figures.py",
    }
    observed = {
        path.relative_to(ROOT / "scripts").as_posix()
        for path in (ROOT / "scripts").rglob("*.py")
    }
    assert observed == expected


def test_reusable_implementation_has_one_import_root() -> None:
    assert (ROOT / "src/codify_virtuoso").is_dir()
    assert not (ROOT / "src/schematic_design_agent").exists()
    assert not (ROOT / "src/workspace").exists()
    assert (ROOT / "src/codify_virtuoso/workspace").is_dir()


def test_active_sources_do_not_reference_retired_package_or_commands() -> None:
    forbidden = (
        "schematic_" + "design_agent",
        "apply_multi_analysis_" + "maestro_manifest.py",
        "export_multi_analysis_" + "maestro_netlist.py",
    )
    roots = (ROOT / "src", ROOT / "scripts", ROOT / "tests", ROOT / ".agents/skills", ROOT / "README.md")
    for root in roots:
        paths = [root] if root.is_file() else root.rglob("*")
        for path in paths:
            if path == Path(__file__):
                continue
            if path.is_file() and path.suffix in {".md", ".py", ".toml", ".json"}:
                content = path.read_text(encoding="utf-8")
                assert not any(token in content for token in forbidden), path


def test_active_code_and_tests_have_no_legacy_pdk_or_site_identity() -> None:
    forbidden = (
        "SDA" + "_TEST",
        *private_patterns(),
    )
    for root in (ROOT / "src", ROOT / "scripts", ROOT / "tests"):
        for path in root.rglob("*.py"):
            assert not any(token.lower() in path.read_text(encoding="utf-8").lower() for token in forbidden), path


def test_manifest_skill_has_no_machine_specific_paths() -> None:
    skill_root = ROOT / ".agents/skills/schematic/schematic-manifest-workflow"
    for path in skill_root.rglob("*.md"):
        content = path.read_text()
        assert "/home/" not in content, path
        assert not any(p.lower() in content.lower() for p in private_patterns()), path


def test_maestro_skill_documents_the_manifest_owned_workflow() -> None:
    skill_root = ROOT / ".agents/skills/maestro/maestro-manifest-workflow"
    workflow = skill_root / "references" / "maestro-manifest-workflow.md"
    assert workflow.is_file()
    content = workflow.read_text(encoding="utf-8")
    assert "maeAddOutput" in content
    assert "export_batch_spectre_scs.py" in content
    assert "/home/" not in content
    assert not any(p.lower() in content.lower() for p in private_patterns())


def test_active_agent_guidance_does_not_depend_on_removed_repository_docs() -> None:
    for path in (ROOT / ".agents/skills").rglob("*.md"):
        content = path.read_text(encoding="utf-8")
        assert "docs/manifests/" not in content, path
        assert "docs/maestro-manifest-workflow.md" not in content, path


def test_schematic_renderer_has_no_gui_capture_dependency() -> None:
    renderer = (ROOT / "src/codify_virtuoso/cadence/render.py").read_text(encoding="utf-8")

    assert "open_window" not in renderer
    assert ".screenshot(" not in renderer
    assert not (ROOT / "scripts/review/capture_schematic.py").exists()
    assert not (ROOT / "src/codify_virtuoso/cadence/visual_review.py").exists()
