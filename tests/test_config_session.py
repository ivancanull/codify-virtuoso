from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from codify_virtuoso.config import load_project_config
from codify_virtuoso.session import connect_verified, verify_bridge_connection


def _config_text() -> str:
    return """[workspace]\nroot = \"..\"\n\n[bridge]\nenv_file = \"/bridge.env\"\nrequire_live_window = true\nprobe_skill = \"1+2\"\nprobe_expected_output = \"3\"\n\n[technology]\nlogical_library = \"example_tech\"\ninstalled_library = \"example_tech_release\"\n\n[reader]\ndefault_view = \"symbol\"\nevidence_root = \"snapshots\"\n\n[renderer]\nraw_run_root = \"/runs\"\n\n[runs]\nroot = \"/runs\"\nlocal_registry_root = \"snapshots/run-registry\"\n\n[inventory]\nlibrary_inventory = \"captures/library-inventory.json\"\n\n[design]\nroot = \"designs\"\n\n[library]\nname = \"example_design\"\nprofile = \"example\"\noa_root = \"/oa\"\n\n[spectre]\ncadence_cshrc_env = \"VB_CADENCE_CSHRC_example\"\npdk_runtime_csh = \"config/fixture_runtime.csh\"\nmodel_root = \"/models\"\nbeol_stack = \"fixture_stack\"\n"""


def test_external_config_resolves_workspace_relative_paths(tmp_path: Path) -> None:
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    config_path = config_dir / "schematic-agent.toml"
    config_path.write_text(_config_text())

    config = load_project_config(config_path)

    assert config.workspace_root == tmp_path
    assert config.inventory_path == tmp_path / "captures/library-inventory.json"
    assert config.local_run_registry_root == tmp_path / "snapshots/run-registry"
    assert config.design_root == tmp_path / "designs"
    assert config.spectre.cadence_cshrc_env == "VB_CADENCE_CSHRC_example"
    assert config.spectre.pdk_runtime_csh == tmp_path / "config/fixture_runtime.csh"
    assert config.spectre.model_root == Path("/models")
    assert config.spectre.beol_stack == "fixture_stack"


def test_verified_session_requires_expected_profile_probe_and_window(tmp_path: Path) -> None:
    calls: list[object] = []
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    config_path = config_dir / "project.toml"
    config_path.write_text(_config_text())
    config = load_project_config(config_path)
    client = SimpleNamespace(
        execute_skill=lambda skill, timeout: SimpleNamespace(output="3", errors=[]),
        list_windows=lambda: [{"num": "1", "name": "CIW"}],
    )
    session = connect_verified(
        config,
        set_env_file=lambda path: calls.append(path),
        load_env=lambda: calls.append("loaded"),
        resolve_profile_info=lambda: SimpleNamespace(profile="example", source="runtime_env"),
        client_factory=lambda profile: client,
    )
    assert session.client is client
    assert calls == [config.bridge.env_file, "loaded"]
    assert session.evidence["window_count"] == 1


def test_generic_bridge_gate_requires_the_explicit_profile_probe_and_window(tmp_path: Path) -> None:
    env_file = tmp_path / "bridge.env"
    env_file.write_text("VB_PROFILE=bridge_profile\n")
    calls: list[object] = []
    client = SimpleNamespace(
        execute_skill=lambda skill, timeout: SimpleNamespace(output="3", errors=[]),
        list_windows=lambda: [{"num": "1", "name": "CIW"}],
    )

    session = verify_bridge_connection(
        env_file=env_file,
        expected_profile="bridge_profile",
        set_env_file=lambda path: calls.append(path),
        load_env=lambda: calls.append("loaded"),
        resolve_profile_info=lambda: SimpleNamespace(profile="bridge_profile", source="runtime_env"),
        client_factory=lambda profile: client,
    )

    assert calls == [env_file, "loaded"]
    assert session.evidence["resolved_profile"] == "bridge_profile"
