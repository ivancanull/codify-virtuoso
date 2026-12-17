from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from codify_virtuoso.cadence.standalone_spectre_runner import (
    DEFAULT_BATCH_SIZE,
    DEFAULT_WORKERS,
    export_campaign_source_decks,
    render_deck,
    parametric_sweep_from_test,
    run_coordinate_test,
    run_pinned_campaign,
    schedule_waves,
    validate_campaign,
    validate_coordinates,
)
from codify_virtuoso.config import BridgeConfig, LibraryConfig, ProjectConfig, SpectreConfig


def _config(raw_root: Path) -> ProjectConfig:
    runtime = raw_root.parent / "fixture_pdk_runtime.csh"
    runtime.write_text("# fixture runtime\n", encoding="utf-8")
    return ProjectConfig(
        workspace_root=raw_root.parent,
        bridge=BridgeConfig(env_file=Path("/bridge.env"), require_live_window=True, probe_skill="1+2", probe_expected_output="3"),
        logical_technology_library="1PDKLIB", installed_technology_library="1PDKLIB", default_view="schematic",
        evidence_root=raw_root.parent / "evidence", raw_run_root=raw_root, run_root=raw_root.parent / "runs",
        inventory_path=raw_root.parent / "inventory.json", local_run_registry_root=raw_root.parent / "registry",
        design_root=raw_root.parent / "designs", library=LibraryConfig(name="fixture_lib", profile="fixture", oa_root=Path("/oa")),
        spectre=SpectreConfig(cadence_cshrc_env="VB_CADENCE_CSHRC_fixture", pdk_runtime_csh=runtime, model_root=Path("/models"), beol_stack="fixture_stack"),
    )


def _campaign(raw_root: Path) -> dict:
    return {
        "kind": "standalone_spectre_campaign_v1", "schema_version": "0.1",
        "maestro": {"library": "fixture_lib", "cell": "fixture_tb", "view": "maestro"},
        "tests": [{"name": "sp_2port", "required_raw_files": ["sp.sp"]}],
        "run_locations": {"raw_root": str(raw_root)},
    }


def test_campaign_defaults_and_coordinate_contract(tmp_path: Path) -> None:
    raw_root = tmp_path / "raw"
    contract = validate_campaign(_campaign(raw_root), _config(raw_root))
    assert contract["workers_W"] == DEFAULT_WORKERS
    assert contract["batch_size_per_worker_B"] == DEFAULT_BATCH_SIZE
    assert contract["use_ade_context"] is False
    coordinates = {"kind": "spectre_coordinate_set_v1", "schema_version": "0.1", "coordinates": [
        {"coordinate_id": "g000_p001", "overrides": {"Ce": "30f", "Lb": "40p"}},
    ]}
    assert validate_coordinates(coordinates)[0]["coordinate_id"] == "g000_p001"


def test_campaign_rejects_stale_readback_binding(tmp_path: Path) -> None:
    raw_root = tmp_path / "raw"
    campaign = _campaign(raw_root)
    campaign["saved_readback"] = {"path": "old-readback.json", "sha256": "0" * 64}
    with pytest.raises(ValueError, match="must not pin saved_readback"):
        validate_campaign(campaign, _config(raw_root))


def test_coordinate_contract_rejects_scheduler_and_invalid_override_name() -> None:
    base = {"kind": "spectre_coordinate_set_v1", "schema_version": "0.1", "coordinates": [
        {"coordinate_id": "p1", "overrides": {"Ce": "30f"}, "worker": 0},
    ]}
    with pytest.raises(ValueError, match="exactly coordinate_id and overrides"):
        validate_coordinates(base)
    base["coordinates"][0].pop("worker")
    base["coordinates"][0]["overrides"] = {"bad name": "30f"}
    with pytest.raises(ValueError, match="coordinate override"):
        validate_coordinates(base)


def test_scheduler_uses_four_queues_and_64_coordinate_waves() -> None:
    coordinates = [{"coordinate_id": "p{:03d}".format(index), "overrides": {}} for index in range(70)]
    waves = schedule_waves(coordinates, workers=4, batch_size=16)
    assert [[len(queue) for queue in wave] for wave in waves] == [[16, 16, 16, 16], [2, 2, 1, 1]]
    assert [item["coordinate_id"] for item in waves[0][0][:3]] == ["p000", "p004", "p008"]
    assert sum(len(queue) for wave in waves for queue in wave) == 70


def test_render_replaces_each_declared_parameter_once(tmp_path: Path) -> None:
    deck = tmp_path / "input.scs"
    deck.write_text("parameters Ce=10f Lb=20p \\\n+  Other=1\nsp sp\n", encoding="utf-8")
    rendered = render_deck(deck, {"Ce": "30f", "Lb": "40p"})
    assert "Ce=30f" in rendered and "Lb=40p" in rendered and "Other=1" in rendered
    with pytest.raises(ValueError, match="not unique"):
        render_deck(deck, {"Missing": "1"})


def test_recovers_one_saved_list_sweep_and_wraps_the_exported_analysis() -> None:
    sweep = parametric_sweep_from_test({"variables": {"Vin": "1m,2m,3m", "VDD": "3.3"}})
    assert sweep == {"variable": "Vin", "values": ["1m", "2m", "3m"]}
    import codify_virtuoso.cadence.standalone_spectre_runner as module
    rendered = module._wrap_analysis_sweep("parameters Vin=1m\nhb hb fundfreqs=[(FIN)] maxharms=[10]\n+ annotate=status\n", sweep)
    assert "sweephb sweep param=Vin values=[1m 2m 3m] {" in rendered
    assert "hb hb fundfreqs=[(FIN)] maxharms=[10]" in rendered


def test_rejects_ambiguous_or_invalid_saved_list_sweeps() -> None:
    with pytest.raises(ValueError, match="more than one"):
        parametric_sweep_from_test({"variables": {"A": "1,2", "B": "3,4"}})
    with pytest.raises(ValueError, match="compact"):
        parametric_sweep_from_test({"variables": {"A": "1, bad value"}})


def test_run_coordinate_requires_completion_marker_and_raw_artifact(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import codify_virtuoso.cadence.standalone_spectre_runner as module

    source = tmp_path / "source" / "input.scs"; source.parent.mkdir(parents=True)
    source.write_text("parameters Ce=10f\nsp sp\n", encoding="utf-8")
    target = tmp_path / "p001"
    runtime = tmp_path / "fixture_pdk_runtime.csh"; runtime.write_text("# fixture runtime\n", encoding="utf-8")

    observed_kwargs: dict[str, object] = {}
    observed_command: list[str] = []

    def fake_run(*args, **kwargs):
        observed_kwargs.update(kwargs)
        observed_command.extend(args[0])
        logs = target / "logs"; raw = target / "raw" / "psf"
        logs.mkdir(parents=True, exist_ok=True); raw.mkdir(parents=True, exist_ok=True)
        (logs / "spectre.out").write_text("spectre completes with 0 errors\n")
        (raw / "sp.sp").write_text("PSF")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(module.subprocess, "run", fake_run)
    result = run_coordinate_test(source_deck=source, target=target, overrides={"Ce": "30f"}, required_raw_files=["sp.sp"], cshrc=Path("/cadence.cshrc"), pdk_runtime_csh=runtime, model_root=Path("/models"), beol_stack="fixture_stack")
    assert result["status"] == "completed"
    assert result["source_deck_sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
    assert Path(result["rendered_deck"]).parent == target / "netlist"
    assert observed_kwargs["start_new_session"] is True
    assert "+aps" not in observed_command[2]


def test_run_coordinate_can_use_fresh_ade_ahdl_context(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import codify_virtuoso.cadence.standalone_spectre_runner as module

    source = tmp_path / "source" / "input.scs"; source.parent.mkdir(parents=True)
    source.write_text("parameters Ce=10f\nsp sp\n", encoding="utf-8")
    target = tmp_path / "p001"
    runtime = tmp_path / "fixture_pdk_runtime.csh"; runtime.write_text("# fixture runtime\n", encoding="utf-8")

    def fake_run(command, **kwargs):
        assert "source /cadence.cshrc; source {}".format(runtime) in command[2]
        assert "setenv SPECTRE_MODEL_PATH" not in command[2]
        assert "setenv BEOL_STACK" not in command[2]
        assert "-env ade" in command[2]
        assert str(target / "ahdl" / "input.ahdlSimDB") in command[2]
        logs = target / "logs"; raw = target / "raw" / "psf"
        logs.mkdir(parents=True, exist_ok=True); raw.mkdir(parents=True, exist_ok=True)
        (logs / "spectre.out").write_text("spectre completes with 0 errors\n")
        (raw / "sp.sp").write_text("PSF")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(module.subprocess, "run", fake_run)
    result = run_coordinate_test(source_deck=source, target=target, overrides={"Ce": "30f"}, required_raw_files=["sp.sp"], cshrc=Path("/cadence.cshrc"), pdk_runtime_csh=runtime, model_root=Path("/models"), beol_stack="fixture_stack", use_ade_context=True)
    assert result["runtime"] == {"use_ade_context": True, "ahdl_simdb": str(target / "ahdl" / "input.ahdlSimDB"), "pdk_runtime_csh": str(runtime), "pdk_runtime_csh_sha256": hashlib.sha256(runtime.read_bytes()).hexdigest(), "model_root": "/models", "beol_stack": "fixture_stack"}


def test_campaign_emits_one_event_after_each_coordinate_manifest(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import codify_virtuoso.cadence.standalone_spectre_runner as module

    raw_root = tmp_path / "raw"
    config = _config(raw_root)
    campaign_path = tmp_path / "campaign.json"
    coordinates_path = tmp_path / "coordinates.json"
    campaign = _campaign(raw_root)
    campaign["scheduler"] = {"workers_W": 2, "batch_size_per_worker_B": 2}
    campaign_path.write_text(json.dumps(campaign), encoding="utf-8")
    coordinates_path.write_text(json.dumps({
        "kind": "spectre_coordinate_set_v1",
        "schema_version": "0.1",
        "coordinates": [
            {"coordinate_id": "p{:03d}".format(index), "overrides": {"Ce": "30f"}}
            for index in range(4)
        ],
    }), encoding="utf-8")

    class Maestro:
        def open_session(self, *_args, **_kwargs):
            return "session"

        def close_session(self, *_args):
            return None

    session = SimpleNamespace(client=SimpleNamespace(maestro=Maestro()), evidence={"status": "ok"})
    source = tmp_path / "source" / "input.scs"
    source.parent.mkdir(parents=True)
    source.write_text("parameters Ce=10f\nsp sp\n", encoding="utf-8")

    monkeypatch.setattr(module, "maestro_view_exists", lambda *_args, **_kwargs: True)
    monkeypatch.setattr(module, "build_readback_manifest", lambda *_args, **_kwargs: {"setup_sha256": "fixture"})
    monkeypatch.setattr(module, "export_contract_from_readback", lambda *_args, **_kwargs: {"maestro": campaign["maestro"]})
    monkeypatch.setattr(module, "validate_readback_export_contract", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(module, "selected_readback_export_test", lambda *_args, **_kwargs: {"variables": {}})
    monkeypatch.setattr(module, "assert_setup_matches_readback", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(module, "read_saved_maestro_setup", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(module, "export_readback_test_netlist", lambda *_args, **_kwargs: {"deck": str(source)})
    monkeypatch.setattr(module, "sha256", lambda _path: "fixture")
    monkeypatch.setattr(module, "run_coordinate_test", lambda **_kwargs: {"status": "completed"})

    import codify_virtuoso.session as session_module

    monkeypatch.setattr(session_module, "connect_verified", lambda *_args, **_kwargs: session)
    monkeypatch.setenv(config.spectre.cadence_cshrc_env, "/cadence.cshrc")
    events = []
    record = module.run_campaign(
        config=config,
        campaign_path=campaign_path,
        coordinates_path=coordinates_path,
        run_id="progress-fixture",
        apply=True,
        coordinate_completed=events.append,
    )

    assert record["status"] == "completed"
    assert len(events) == 4
    assert {event["coordinate_id"] for event in events} == {"p000", "p001", "p002", "p003"}
    assert all(Path(event["manifest"]).is_file() for event in events)


def test_pinned_campaign_reuses_one_hash_verified_source_deck(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import codify_virtuoso.cadence.standalone_spectre_runner as module

    raw_root = tmp_path / "raw"
    config = _config(raw_root)
    campaign_path = tmp_path / "campaign.json"
    coordinates_path = tmp_path / "coordinates.json"
    campaign = _campaign(raw_root)
    campaign["runtime"] = {"use_ade_context": False}
    campaign_path.write_text(json.dumps(campaign), encoding="utf-8")
    coordinates_path.write_text(json.dumps({
        "kind": "spectre_coordinate_set_v1", "schema_version": "0.1",
        "coordinates": [{"coordinate_id": "p001", "overrides": {"Ce": "30f"}}],
    }), encoding="utf-8")
    source = tmp_path / "pinned" / "input.scs"
    source.parent.mkdir(parents=True)
    source.write_text("parameters Ce=10f\nsp sp\n", encoding="utf-8")
    calls = []

    def fake_run_coordinate_test(**kwargs):
        calls.append(kwargs)
        return {"status": "completed", "raw_psf": str(tmp_path / "raw"), "logs": {}}

    monkeypatch.setattr(module, "run_coordinate_test", fake_run_coordinate_test)
    monkeypatch.setenv(config.spectre.cadence_cshrc_env, "/cadence.cshrc")
    record = run_pinned_campaign(
        config=config,
        campaign_path=campaign_path,
        coordinates_path=coordinates_path,
        run_id="pinned-fixture",
        pinned_source_decks={"sp_2port": {"deck": str(source), "sha256": hashlib.sha256(source.read_bytes()).hexdigest(), "parametric_sweep": None}},
        apply=True,
    )

    assert record["status"] == "completed"
    assert len(calls) == 1
    assert calls[0]["source_deck"] == source
    assert calls[0]["use_ade_context"] is False
    assert (raw_root / "pinned-fixture" / "inputs" / "pinned-source-decks.json").is_file()


def test_export_pinned_source_decks_records_readback_and_deck_hash(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import codify_virtuoso.cadence.standalone_spectre_runner as module
    import codify_virtuoso.session as session_module

    raw_root = tmp_path / "raw"
    config = _config(raw_root)
    campaign_path = tmp_path / "campaign.json"
    campaign = _campaign(raw_root)
    campaign_path.write_text(json.dumps(campaign), encoding="utf-8")

    class Maestro:
        def open_session(self, *_args, **_kwargs):
            return "session"

        def close_session(self, *_args):
            return None

    source = tmp_path / "exported" / "input.scs"
    source.parent.mkdir(parents=True)
    source.write_text("parameters Ce=10f\nsp sp\n", encoding="utf-8")
    session = SimpleNamespace(client=SimpleNamespace(maestro=Maestro()), evidence={"status": "ok"})
    monkeypatch.setattr(session_module, "connect_verified", lambda *_args, **_kwargs: session)
    monkeypatch.setattr(module, "maestro_view_exists", lambda *_args, **_kwargs: True)
    monkeypatch.setattr(module, "read_saved_maestro_setup", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(module, "build_readback_manifest", lambda *_args, **_kwargs: {"setup_sha256": "fixture"})
    monkeypatch.setattr(module, "export_contract_from_readback", lambda *_args, **_kwargs: {"maestro": campaign["maestro"]})
    monkeypatch.setattr(module, "validate_readback_export_contract", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(module, "selected_readback_export_test", lambda *_args, **_kwargs: {"variables": {}})
    monkeypatch.setattr(module, "assert_setup_matches_readback", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(module, "export_readback_test_netlist", lambda *_args, **_kwargs: {"deck": str(source)})

    record = export_campaign_source_decks(config=config, campaign_path=campaign_path, target=tmp_path / "pinned-decks")

    assert record["status"] == "completed"
    assert record["saved_maestro_snapshot"]["setup_sha256"] == "fixture"
    assert record["source_decks"]["sp_2port"]["sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
