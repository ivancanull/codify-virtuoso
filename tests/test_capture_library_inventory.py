"""Unit tests for the bounded read-only library inventory helper."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

from codify_virtuoso.cadence import library_reader as reader


ROOT = Path(__file__).parents[1]


def load_capture_library_inventory_script():
    spec = importlib.util.spec_from_file_location(
        f"capture_library_inventory_{uuid4().hex}", ROOT / "scripts/read/capture_library_inventory.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_parse_inventory_text_sorts_cells_and_views() -> None:
    assert reader.parse_inventory_text('"zcell|symbol schematic\\nacell|layout symbol\\n"') == [
        {"name": "acell", "views": ["layout", "symbol"]},
        {"name": "zcell", "views": ["schematic", "symbol"]},
    ]


def test_library_inventory_skill_is_bounded_to_the_requested_library() -> None:
    skill = reader.library_inventory_skill("analogLib")
    assert 'ddGetObj("analogLib")' in skill
    assert "ddGetLibList" not in skill
    assert "dbOpenCellViewByType" not in skill
    assert "dbSave" not in skill


def test_read_library_records_verified_technology_binding() -> None:
    client = SimpleNamespace(
        library=SimpleNamespace(
            get=lambda name: SimpleNamespace(
                name=name,
                path="/readonly/pdk/fixture",
                technology_library="fixture_tech",
            )
        ),
        execute_skill=lambda skill, timeout: SimpleNamespace(
            output='"fixture_device|symbol\\n"', errors=[]
        ),
    )

    assert reader.read_library(client, "fixture_pdk") == {
        "name": "fixture_pdk",
        "path": "/readonly/pdk/fixture",
        "technology_library": "fixture_tech",
        "cells": [{"name": "fixture_device", "views": ["symbol"]}],
    }


def test_require_technology_binding_rejects_an_unexpected_technology() -> None:
    with pytest.raises(RuntimeError, match="expected 'fixture_tech'.*observed 'other_tech'"):
        reader.require_technology_binding(
            {"name": "fixture_pdk", "technology_library": "other_tech"},
            "fixture_tech",
        )


def test_capture_library_inventory_records_explicit_libraries_and_binding_checks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = load_capture_library_inventory_script()
    config = SimpleNamespace()
    bindings = {
        "source_library": "source_technology",
    }
    client = SimpleNamespace(
        library=SimpleNamespace(
            get=lambda name: SimpleNamespace(
                name=name, path=f"/readonly/{name}", technology_library=bindings[name]
            )
        ),
        execute_skill=lambda skill, timeout: SimpleNamespace(output='"cell|symbol\\n"', errors=[]),
    )
    output = tmp_path / "inventory.json"
    monkeypatch.setattr(module, "load_project_config", lambda path: config)
    monkeypatch.setattr(
        module,
        "connect_verified",
        lambda supplied_config: SimpleNamespace(client=client, evidence={"resolved_profile": "example"}),
    )
    monkeypatch.setattr(
        module.sys,
        "argv",
        [
            "capture_library_inventory.py",
            "--config",
            "project.toml",
            "--library",
            "source_library",
            "--require-technology-binding",
            "source_library=source_technology",
            "--output",
            str(output),
        ],
    )

    assert module.main() == 0
    inventory = json.loads(output.read_text())
    assert inventory["requested_libraries"] == ["source_library"]
    assert inventory["technology_binding_checks"] == [
        {
            "library": "source_library",
            "expected": "source_technology",
            "observed": "source_technology",
        }
    ]


def test_capture_library_inventory_reads_all_loaded_libraries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = load_capture_library_inventory_script()
    client = SimpleNamespace(
        library=SimpleNamespace(
            list=lambda: ["z_library", "a_library"],
            get=lambda name: SimpleNamespace(
                name=name, path=f"/readonly/{name}", technology_library="source_technology"
            ),
        ),
        execute_skill=lambda skill, timeout: SimpleNamespace(output='"cell|symbol\\n"', errors=[]),
    )
    output = tmp_path / "inventory.json"
    monkeypatch.setattr(module, "load_project_config", lambda path: SimpleNamespace())
    monkeypatch.setattr(
        module,
        "connect_verified",
        lambda supplied_config: SimpleNamespace(client=client, evidence={"resolved_profile": "gf22_fdsa"}),
    )
    monkeypatch.setattr(
        module.sys,
        "argv",
        [
            "capture_library_inventory.py",
            "--config",
            "project.toml",
            "--all-loaded",
            "--output",
            str(output),
        ],
    )

    assert module.main() == 0
    inventory = json.loads(output.read_text())
    assert inventory["library_selection"] == "all_loaded"
    assert inventory["requested_libraries"] == ["a_library", "z_library"]
