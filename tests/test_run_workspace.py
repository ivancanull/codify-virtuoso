from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from codify_virtuoso.run_workspace import initialize_evidence_directory, initialize_run


def test_initialize_run_derives_a_cell_index_from_the_configured_inventory(tmp_path: Path) -> None:
    inventory_path = tmp_path / "captures" / "library-inventory.json"
    inventory_path.parent.mkdir(parents=True)
    inventory_path.write_text(
        json.dumps(
            {
                "libraries": [
                    {
                        "name": "fixture_pdk",
                        "path": "/readonly/fixture_pdk",
                        "technology_library": "fixture_tech",
                        "cells": [{"name": "fixture_device", "views": ["symbol"]}],
                    }
                ]
            }
        )
    )
    config = SimpleNamespace(
        run_root=tmp_path / "external-runs",
        inventory_path=inventory_path,
        local_run_registry_root=tmp_path / "project" / "evidence/run-registry",
    )

    workspace = initialize_run(
        config,
        run_id="common-emitter-v1",
    )

    assert workspace.run_dir == tmp_path / "external-runs/common-emitter-v1"
    assert (workspace.run_dir / "results").is_dir()
    assert (workspace.run_dir / "cell-information").is_dir()
    assert json.loads((workspace.run_dir / "cell-index.json").read_text())["libraries"] == [
        {
            "name": "fixture_pdk",
            "path": "/readonly/fixture_pdk",
            "technology_library": "fixture_tech",
            "cells": [{"name": "fixture_device", "views": ["symbol"]}],
        }
    ]
    assert json.loads(workspace.registry_record.read_text())["status"] == "ready"

    with pytest.raises(FileExistsError, match="local run mapping"):
        initialize_run(
            config,
            run_id="common-emitter-v1",
        )


def test_initialize_evidence_directory_uses_the_exact_caller_path(tmp_path: Path) -> None:
    evidence_dir = tmp_path / "designs" / "fixture" / "evidence" / "maestro-create"

    assert initialize_evidence_directory(evidence_dir) == evidence_dir.resolve()
    assert evidence_dir.is_dir()

    with pytest.raises(FileExistsError, match="refusing to overwrite evidence directory"):
        initialize_evidence_directory(evidence_dir)
