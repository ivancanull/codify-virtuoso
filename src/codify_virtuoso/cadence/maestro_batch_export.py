"""Describe one Maestro-exported Spectre deck for standalone batch execution."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any


SCHEMA_VERSION = "0.1"


def materialize_batch_decks(
    *,
    run_dir: Path,
    source_deck: Path,
    execution_id: str = "single",
) -> list[dict[str, object]]:
    """Record the one unmodified Maestro-exported deck for manual reuse."""
    run_dir = run_dir.resolve()
    source_deck = source_deck.resolve()
    try:
        source_deck.relative_to(run_dir)
    except ValueError as error:
        raise ValueError("source deck must be inside its explicit run directory") from error
    source_hash = hashlib.sha256(source_deck.read_bytes()).hexdigest()
    return [_batch_deck_entry(run_dir, source_deck, source_hash, execution_id)]


def _batch_deck_entry(
    run_dir: Path,
    deck: Path,
    source_hash: str,
    execution_id: str,
) -> dict[str, object]:
    deck_dir = deck.parent
    deck_relative = deck.relative_to(run_dir)
    if not execution_id or any(char not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789._-" for char in execution_id):
        raise ValueError("execution_id must contain only letters, digits, '.', '_' or '-'")
    log_path = run_dir / "logs" / "batch-spectre" / execution_id / "spectre.out"
    raw_path = run_dir / "results" / "batch-spectre" / execution_id / "psf"
    return {
        "path": str(deck_relative),
        "sha256": hashlib.sha256(deck.read_bytes()).hexdigest(),
        "source_deck_sha256": source_hash,
        "working_directory": str(deck_relative.parent),
        "command": [
            "spectre", deck.name, "+escchars", "+log", os.path.relpath(log_path, deck_dir),
            "-format", "psfxl", "-raw", os.path.relpath(raw_path, deck_dir),
        ],
        "log": str(log_path.relative_to(run_dir)),
        "raw_results": str(raw_path.relative_to(run_dir)),
    }


def build_batch_spectre_record(
    *,
    run_dir: Path,
    decks: list[dict[str, object]],
    maestro: dict[str, Any],
    test_name: str,
    analysis_name: str,
    outputs: list[dict[str, Any]],
    deck_check: dict[str, Any],
    parametric_sweep: dict[str, Any] | None,
) -> dict[str, object]:
    """Bind exported input.scs decks to standalone Spectre invocations.

    The command is intentionally recorded, not executed.  It is relative to
    the deck directory so a copied run remains self-contained except for the
    model paths that Maestro resolved into the deck.
    """
    if not decks:
        raise ValueError("batch export requires at least one materialized deck")
    return {
        "schema_version": SCHEMA_VERSION,
        "kind": "maestro_batch_spectre_export",
        "status": "batch_ready",
        "source": {
            "maestro": maestro,
            "test": test_name,
            "analysis": analysis_name,
        },
        "outputs": normalize_output_contract(outputs),
        "deck_audit": deck_check,
        "batch_execution": {
            "mode": "single_unmodified_maestro_export",
            "decks": decks,
        },
        "manual_sweep_intent": parametric_sweep,
        "limitations": [
            "This export does not execute Spectre.",
            "The input.scs deck is byte-for-byte the Maestro export; no Spectre sweep is inserted.",
            "When manual_sweep_intent is present, the user must edit a copy of input.scs and validate that standalone Spectre sweep independently.",
            "Run the recorded command from the listed working directory in the project Cadence shell.",
            "The deck may reference protected PDK model files by path; this record does not copy them.",
        ],
    }


def normalize_output_contract(outputs: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Preserve Maestro output intent beside the Spectre-native ``save`` list.

    A Spectre deck has no Maestro ``maeAddOutput`` equivalent: its raw outputs
    are the saved nets and terminal currents.  This sidecar tells a batch PSF
    reader which saved quantity belongs to each manifest-defined output.
    """
    normalized: list[dict[str, str]] = []
    for output in outputs:
        name = output.get("name")
        output_type = output.get("output_type")
        if not all(isinstance(value, str) and value for value in (name, output_type)):
            raise ValueError("batch output contract requires a named output")
        if output_type == "point":
            expression = output.get("expression")
            if not isinstance(expression, str) or not expression:
                raise ValueError("batch point output requires expression")
            normalized.append(
                {
                    "name": name,
                    "output_type": output_type,
                    "quantity": "maestro_expression",
                    "unit": "declared_by_expression",
                    "maestro_expression": expression,
                }
            )
            continue
        signal_name = output.get("signal_name")
        if not isinstance(signal_name, str) or not signal_name:
            raise ValueError("batch raw output requires signal_name")
        if output_type == "net":
            quantity, unit, expression = "voltage", "V", 'v("{}")'.format(signal_name)
        elif output_type == "terminal":
            quantity, unit, expression = "current", "A", 'i("{}")'.format(signal_name)
        else:
            raise ValueError("batch output contract supports net and terminal outputs only")
        normalized.append(
            {
                "name": name,
                "output_type": output_type,
                "signal_name": signal_name,
                "quantity": quantity,
                "unit": unit,
                "postprocess_expression": expression,
            }
        )
    if not normalized:
        raise ValueError("batch output contract requires at least one output")
    return normalized
