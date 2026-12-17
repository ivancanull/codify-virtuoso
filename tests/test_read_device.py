"""Unit tests for the read-only symbol and CDF device reader."""

from __future__ import annotations

import pytest

from codify_virtuoso.cadence import device_reader as reader


def test_cdf_skill_is_read_only_and_binds_explicit_identity() -> None:
    skill = reader.cdf_read_skill("analogLib", "res")
    assert 'ddGetObj("analogLib" "res")' in skill
    assert "cdfGetBaseCellCDF" in skill
    assert "dbOpenCellViewByType" not in skill
    assert "dbSave" not in skill
    assert "list(list() list() list() list() list() list())" in skill
    assert "list(getq(spectre termOrder))" in skill


def test_cdf_skill_rejects_non_identifier_input() -> None:
    with pytest.raises(ValueError, match="identifier"):
        reader.cdf_read_skill("analogLib", 'res") dbSave(nil)')


def test_cdf_skill_accepts_a_digit_prefixed_library_name() -> None:
    skill = reader.cdf_read_skill("1PDKLIB", "device_cell")
    assert 'ddGetObj("1PDKLIB" "device_cell")' in skill


def test_parse_cdf_output_preserves_parameter_metadata() -> None:
    result = reader.parse_cdf_output(
        '(("r" "temp") ("1k" "27") ("string" "string") (t nil) (("PLUS" "MINUS")) (("r")))'
    )
    assert result == {
        "parameters": [
            {"name": "r", "default": "1k", "type": "string", "editable": True},
            {"name": "temp", "default": "27", "type": "string", "editable": None},
        ],
        "spectre": {"term_order": ["PLUS", "MINUS"], "instance_parameters": ["r"]},
    }


def test_parse_cdf_output_accepts_cadence_nil_for_a_cdf_free_wrapper() -> None:
    assert reader.parse_cdf_output("(nil nil nil nil nil nil)") == {
        "parameters": [],
        "spectre": {"term_order": [], "instance_parameters": []},
    }


def test_read_device_preserves_symbol_selection_boxes_for_placement_preflight() -> None:
    class Symbol:
        @staticmethod
        def read_ports(library: str, cell: str, *, view: str) -> dict[str, object]:
            assert (library, cell, view) == ("fixture_lib", "stage", "symbol")
            return {
                "terms": [{"name": "IN"}, {"name": "OUT"}],
                "selectionBoxes": [[[0.0, -0.5], [2.0, 0.5]]],
            }

    class Result:
        errors: list[str] = []
        output = "(nil nil nil nil nil nil)"

    class Client:
        symbol = Symbol()

        @staticmethod
        def execute_skill(skill: str, *, timeout: int) -> Result:
            assert timeout == 30
            return Result()

    device = reader.read_device(Client(), "fixture_lib", "stage", "symbol")

    assert device["symbol"]["selection_boxes"] == [[[0.0, -0.5], [2.0, 0.5]]]
