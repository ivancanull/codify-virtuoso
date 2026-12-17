"""The environment gate must classify a new machine before any Cadence call."""

from __future__ import annotations

from pathlib import Path

from codify_virtuoso.workspace.environment import FAILED, OK, WARNING, check_environment, render_report


def _status(report: dict[str, object], name: str) -> str:
    for check in report["checks"]:
        if check["name"] == name:
            return check["status"]
    raise AssertionError(f"missing check: {name}")


def _detail(report: dict[str, object], name: str) -> str:
    for check in report["checks"]:
        if check["name"] == name:
            return check["detail"]
    raise AssertionError(f"missing check: {name}")


def _write_project(root: Path, *, oa_root: Path, model_root: Path) -> Path:
    """Write one complete project contract whose site paths point into a sandbox."""
    env_file = root / "private" / "bridge.env"
    env_file.parent.mkdir(parents=True, exist_ok=True)
    env_file.write_text("VB_PROFILE=sandbox\n", encoding="utf-8")
    env_file.chmod(0o600)

    runtime_csh = root / "config" / "runtime.csh"
    runtime_csh.parent.mkdir(parents=True, exist_ok=True)
    runtime_csh.write_text("#!/bin/tcsh -f\n", encoding="utf-8")

    for name in ("designs", "evidence"):
        (root / name).mkdir(parents=True, exist_ok=True)

    config_path = root / "config" / "project.toml"
    config_path.write_text(
        "[workspace]\n"
        'root = ".."\n\n'
        "[bridge]\n"
        f'env_file = "{env_file}"\n'
        "require_live_window = true\n"
        'probe_skill = "1+2"\n'
        'probe_expected_output = "3"\n\n'
        "[technology]\n"
        'logical_library = "SANDBOX"\n'
        'installed_library = "SANDBOX"\n\n'
        "[reader]\n"
        'default_view = "schematic"\n'
        'evidence_root = "evidence"\n\n'
        "[renderer]\n"
        f'raw_run_root = "{root / "runs" / "raw"}"\n\n'
        "[runs]\n"
        f'root = "{root / "runs"}"\n'
        'local_registry_root = "run-registry"\n\n'
        "[inventory]\n"
        'library_inventory = "evidence/library-inventory.json"\n\n'
        "[design]\n"
        'root = "designs"\n\n'
        "[library]\n"
        'name = "sandbox_library"\n'
        'profile = "sandbox_profile"\n'
        f'oa_root = "{oa_root}"\n\n'
        "[spectre]\n"
        'cadence_cshrc_env = "VB_CADENCE_CSHRC_sandbox_profile"\n'
        'pdk_runtime_csh = "config/runtime.csh"\n'
        f'model_root = "{model_root}"\n'
        'beol_stack = "SANDBOX_STACK"\n',
        encoding="utf-8",
    )
    return config_path


def test_local_toolchain_is_reported_without_a_project() -> None:
    report = check_environment()
    assert _status(report, "python") == OK
    assert _status(report, "codify_virtuoso") == OK
    assert _status(report, "codify_scripts") == OK
    assert report["status"] in {"ready", "blocked"}


def test_a_complete_sandbox_project_is_ready(tmp_path) -> None:
    oa_root = tmp_path / "oa"
    model_root = tmp_path / "models"
    oa_root.mkdir()
    model_root.mkdir()
    config_path = _write_project(tmp_path / "workspace", oa_root=oa_root, model_root=model_root)

    report = check_environment(config_path=config_path)

    assert _status(report, "project_config") == OK
    assert _status(report, "bridge_env_file") == OK
    assert _status(report, "oa_root") == OK
    assert _status(report, "spectre_model_root") == OK
    # Run roots are created by the flow itself, so absence is not a blocker.
    assert _status(report, "run_root") == WARNING
    assert _status(report, "raw_run_root") == WARNING


def test_a_missing_site_path_blocks_the_environment(tmp_path) -> None:
    model_root = tmp_path / "models"
    model_root.mkdir()
    config_path = _write_project(tmp_path / "workspace", oa_root=tmp_path / "absent-oa", model_root=model_root)

    report = check_environment(config_path=config_path)

    assert _status(report, "oa_root") == FAILED
    assert report["status"] == "blocked"


def test_a_group_readable_bridge_env_is_reported_without_its_contents(tmp_path) -> None:
    oa_root = tmp_path / "oa"
    model_root = tmp_path / "models"
    oa_root.mkdir()
    model_root.mkdir()
    config_path = _write_project(tmp_path / "workspace", oa_root=oa_root, model_root=model_root)
    (tmp_path / "workspace" / "private" / "bridge.env").chmod(0o644)

    report = check_environment(config_path=config_path)

    assert _status(report, "bridge_env_file") == WARNING
    assert "VB_PROFILE" not in _detail(report, "bridge_env_file")


def test_an_unparsable_project_contract_fails_before_any_path_check(tmp_path) -> None:
    config_path = tmp_path / "project.toml"
    config_path.write_text("[workspace]\n", encoding="utf-8")

    report = check_environment(config_path=config_path)

    assert _status(report, "project_config") == FAILED
    assert report["status"] == "blocked"
    assert not any(check["name"] == "oa_root" for check in report["checks"])


def test_the_text_report_names_every_check_and_the_verdict() -> None:
    report = check_environment()
    rendered = render_report(report)
    for check in report["checks"]:
        assert check["name"] in rendered
    assert f"environment: {report['status']}" in rendered
