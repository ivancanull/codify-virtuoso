"""Tests for alias identity gating in the foreign OA reader."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from codify_virtuoso.cadence import foreign_oa_reader as reader


def test_foreign_reader_requires_the_exact_physical_library(monkeypatch: pytest.MonkeyPatch) -> None:
    client = SimpleNamespace(
        library=SimpleNamespace(
            get=lambda _: SimpleNamespace(
                name="FOREIGN_OA_ALIAS",
                path="/readonly/foreign-library",
                technology_library="foreign_technology",
            )
        )
    )
    monkeypatch.setattr(reader, "read_saved_schematic", lambda *_: {"readback": {"nets": {}}})
    record = reader.read_foreign_schematic(
        client, "FOREIGN_OA_ALIAS", "/readonly/foreign-library", "target_cell"
    )
    assert record["status"] == "partial_readonly"
    assert record["foreign_oa"]["technology_loaded"] is False


def test_foreign_reader_stops_before_oa_read_on_name_collision(monkeypatch: pytest.MonkeyPatch) -> None:
    client = SimpleNamespace(
        library=SimpleNamespace(
            get=lambda _: SimpleNamespace(
                name="FOREIGN_OA_ALIAS",
                path="/readonly/colliding-library",
                technology_library="other_technology",
            )
        )
    )
    monkeypatch.setattr(reader, "read_saved_schematic", lambda *_: pytest.fail("must not read"))
    with pytest.raises(RuntimeError, match="alias path mismatch"):
        reader.read_foreign_schematic(
            client, "FOREIGN_OA_ALIAS", "/readonly/foreign-library", "target_cell"
        )
