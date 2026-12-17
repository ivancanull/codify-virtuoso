from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from codify_virtuoso.cadence.maestro_batch_export import build_batch_spectre_record, materialize_batch_decks, normalize_output_contract


def test_records_a_relative_batch_command_with_audited_deck(tmp_path: Path) -> None:
    run_dir = tmp_path / "TB_fixture_L3_20260812T120000Z"
    deck = run_dir / "outputs" / "netlist" / "input.scs"
    deck.parent.mkdir(parents=True)
    deck.write_text("simulator lang=spectre\n", encoding="utf-8")

    decks = materialize_batch_decks(run_dir=run_dir, source_deck=deck)
    record = build_batch_spectre_record(
        run_dir=run_dir,
        decks=decks,
        maestro={"library": "fixture_lib", "cell": "fixture_tb", "corner": "Nominal"},
        test_name="hb_1tone",
        analysis_name="hb",
        outputs=[
            {"name": "/OUT", "output_type": "net", "signal_name": "/OUT"},
            {"name": "/VDD/PLUS", "output_type": "terminal", "signal_name": "/VDD/PLUS"},
        ],
        deck_check={"required_facts": ["analysis_hb"]},
        parametric_sweep=None,
    )

    assert record["status"] == "batch_ready"
    assert record["source"] == {
        "maestro": {"library": "fixture_lib", "cell": "fixture_tb", "corner": "Nominal"},
        "test": "hb_1tone",
        "analysis": "hb",
    }
    assert record["outputs"] == [
        {
            "name": "/OUT",
            "output_type": "net",
            "signal_name": "/OUT",
            "quantity": "voltage",
            "unit": "V",
            "postprocess_expression": 'v("/OUT")',
        },
        {
            "name": "/VDD/PLUS",
            "output_type": "terminal",
            "signal_name": "/VDD/PLUS",
            "quantity": "current",
            "unit": "A",
            "postprocess_expression": 'i("/VDD/PLUS")',
        },
    ]
    assert record["deck_audit"] == {"required_facts": ["analysis_hb"]}
    assert record["batch_execution"]["mode"] == "single_unmodified_maestro_export"
    assert record["manual_sweep_intent"] is None
    batch_deck = record["batch_execution"]["decks"][0]
    assert batch_deck["path"] == "outputs/netlist/input.scs"
    assert batch_deck["sha256"] == hashlib.sha256(deck.read_bytes()).hexdigest()
    assert batch_deck["working_directory"] == "outputs/netlist"
    assert batch_deck["command"] == [
        "spectre",
        "input.scs",
        "+escchars",
        "+log",
        "../../logs/batch-spectre/single/spectre.out",
        "-format",
        "psfxl",
        "-raw",
        "../../results/batch-spectre/single/psf",
    ]


def test_keeps_one_unmodified_deck_when_maestro_has_a_sweep(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    deck = run_dir / "outputs" / "netlist" / "input.scs"
    deck.parent.mkdir(parents=True)
    deck.write_text("parameters VIN=1m VDD=1.2\nhb hb\n", encoding="utf-8")
    before = deck.read_bytes()
    decks = materialize_batch_decks(run_dir=run_dir, source_deck=deck)
    assert len(decks) == 1
    assert decks[0]["path"] == "outputs/netlist/input.scs"
    assert deck.read_bytes() == before


def test_records_a_test_specific_standalone_result_destination(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    deck = run_dir / "outputs" / "dc_op" / "netlist" / "input.scs"
    deck.parent.mkdir(parents=True)
    deck.write_text("simulator lang=spectre\n", encoding="utf-8")

    decks = materialize_batch_decks(run_dir=run_dir, source_deck=deck, execution_id="dc_op")

    assert decks[0]["path"] == "outputs/dc_op/netlist/input.scs"
    assert decks[0]["log"] == "logs/batch-spectre/dc_op/spectre.out"
    assert decks[0]["raw_results"] == "results/batch-spectre/dc_op/psf"


def test_rejects_a_deck_outside_the_explicit_run(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    deck = tmp_path / "outside.scs"
    deck.write_text("simulator lang=spectre\n", encoding="utf-8")

    with pytest.raises(ValueError, match="inside its explicit run"):
        materialize_batch_decks(
            run_dir=run_dir,
            source_deck=deck,
        )


def test_records_point_outputs_as_maestro_only_metadata() -> None:
    assert normalize_output_contract([
        {"name": "Gain_HB_dB", "output_type": "point", "expression": "difference(Pout_dBm Pin_dBm)"}
    ]) == [{
        "name": "Gain_HB_dB",
        "output_type": "point",
        "quantity": "maestro_expression",
        "unit": "declared_by_expression",
        "maestro_expression": "difference(Pout_dBm Pin_dBm)",
    }]
