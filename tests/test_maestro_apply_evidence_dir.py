from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from codify_virtuoso.operations import maestro as ops


def test_apply_uses_explicit_evidence_dir_without_initializing_an_rdf_run(tmp_path: Path, monkeypatch) -> None:
    manifest_path = tmp_path / "maestro_manifest.json"
    manifest_path.write_text("{}\n", encoding="utf-8")
    evidence_dir = tmp_path / "design" / "evidence" / "maestro-create"
    manifest = {
        "oa": {"library": "fixture_lib", "cell": "fixture_tb", "view": "schematic"},
        "maestro": {"library": "fixture_lib", "cell": "fixture_tb", "view": "maestro"},
    }

    monkeypatch.setattr(ops, "load_manifest", lambda _path: manifest)
    monkeypatch.setattr(ops, "initialize_run", lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError()))
    monkeypatch.setattr(ops, "connect_verified", lambda *_args, **_kwargs: SimpleNamespace(client=object(), evidence={}))
    monkeypatch.setattr(ops, "maestro_view_exists", lambda *_args, **_kwargs: False)
    monkeypatch.setattr(ops, "apply_setup", lambda *_args, **_kwargs: {"readback": "fixture"})

    result = ops.apply_setup_manifest(object(), manifest_path, evidence_dir=evidence_dir)

    assert result["status"] == "l2_maestro_setup_verified"
    record = json.loads((evidence_dir / "manifest.json").read_text(encoding="utf-8"))
    assert record["status"] == "l2_maestro_setup_verified"
    assert record["evidence_dir"] == str(evidence_dir.resolve())
    assert "run_id" not in record
    assert (evidence_dir / "inputs" / "maestro_manifest.json").read_text(encoding="utf-8") == "{}\n"
