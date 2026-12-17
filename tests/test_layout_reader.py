"""Offline tests for the PDK layout PCell reader: SKILL text, parsing, and status detection."""

from __future__ import annotations

import pytest

from codify_virtuoso.cadence import layout_reader as reader


SCRATCH = {"scratch_library": "fixture_scratch_lib", "scratch_cell": "fixture_probe"}


def _skill(**kwargs: str) -> str:
    return reader.device_layout_skill(pdk_library="fixture_pdk", cell="fixture_fet", **SCRATCH, **kwargs)


def test_device_skill_uses_an_unsaved_scratch_cellview_and_purges_it() -> None:
    skill = _skill()
    assert 'dbOpenCellViewByType("fixture_scratch_lib" "fixture_probe" "layout" "maskLayout" "s")' in skill
    assert 'dbCreateParamInstByMasterName(cdCv "fixture_pdk" "fixture_fet" "layout"' in skill
    assert "dbPurge(cdCv)" in skill
    for forbidden in ("dbSave", "dbDelete", "ddDeleteObj", "dbOpenCellViewByType(\"fixture_scratch_lib\" \"fixture_probe\" \"layout\" \"maskLayout\" \"w\")"):
        assert forbidden not in skill
    # The scratch cell must not exist on disk and a non-scratch open cellview is never purged.
    assert 'member("fixture_probe" cdLib~>cells~>name) list("scratch_cell_exists")' in skill
    assert 'cdOld~>mode != "s"' in skill


def test_device_skill_never_names_a_lambda_argument_t() -> None:
    skill = _skill()
    assert "lambda((t)" not in skill
    assert "lambda((t " not in skill


def test_device_skill_skips_mosaics_in_the_instance_walk() -> None:
    skill = _skill()
    assert 'setof(item mst~>instances item~>objType != "mosaic")' in skill
    assert "car(mos~>tileArray)" in skill


def test_skill_rejects_non_identifier_input() -> None:
    with pytest.raises(ValueError, match="identifier"):
        reader.device_layout_skill(pdk_library="fixture_pdk", cell='x") dbSave(cv', **SCRATCH)
    with pytest.raises(ValueError, match="identifier"):
        reader.preflight_skill(pdk_library="fixture_pdk", scratch_library="a b", scratch_cell="c")


def test_parameter_list_uses_observed_pcell_types() -> None:
    types = {"wf": "string", "nf": "int", "ratio": "float", "strap": "boolean"}
    skill = reader.parameter_list_skill({"wf": "1u", "nf": 2, "ratio": 0.5, "strap": "FALSE"}, types)
    assert skill == (
        'list(list("wf" "string" "1u") list("nf" "int" 2) '
        'list("ratio" "float" 0.5) list("strap" "boolean" nil))'
    )
    assert reader.parameter_list_skill({}, types) == "nil"
    with pytest.raises(ValueError, match="no settable type"):
        reader.parameter_list_skill({"unknown": 1}, types)
    with pytest.raises(ValueError, match="integer"):
        reader.parameter_list_skill({"nf": 1.5}, types)


def test_decode_value_keeps_strings_apart_from_numbers() -> None:
    assert reader.decode_value('"440n"') == "440n"
    assert reader.decode_value('"1"') == "1"
    assert reader.decode_value("1") == 1
    assert reader.decode_value("2.5e-07") == 2.5e-07
    assert reader.decode_value("nil") is None
    assert reader.decode_value("t") is True
    assert reader.decode_value("(1 2)") == "(1 2)"


def test_parse_preflight_and_requirements() -> None:
    facts = reader.parse_preflight('("ok" "ok" "fixture_tech" "absent" "closed" ("res_a" "fet_b"))')
    assert facts["layout_cells"] == ["fet_b", "res_a"]
    reader.require_preflight(facts, expected_technology="fixture_tech")
    with pytest.raises(RuntimeError, match="technology"):
        reader.require_preflight(facts, expected_technology="other_tech")
    with pytest.raises(RuntimeError, match="scratch cell"):
        reader.require_preflight({**facts, "scratch_cell_on_disk": "exists"}, expected_technology="fixture_tech")
    with pytest.raises(RuntimeError, match="non-scratch"):
        reader.require_preflight({**facts, "scratch_cellview_open": "a"}, expected_technology="fixture_tech")


def test_parse_cdf_parameters() -> None:
    raw = '("ok" (("w" "Width" "string" "\\"440n\\"" "lengthMetric") ("nf" "Fingers" "int" "1" nil)))'
    assert reader.parse_cdf_parameters(raw) == {
        "status": "ok",
        "parameters": [
            {"name": "w", "prompt": "Width", "type": "string", "default": "440n", "units": "lengthMetric"},
            {"name": "nf", "prompt": "Fingers", "type": "int", "default": 1, "units": None},
        ],
    }
    assert reader.parse_cdf_parameters('("no_cdf" nil)') == {"status": "no_cdf", "parameters": []}


# A synthetic two-terminal device: the gate has two pins, the bulk none, plus one nested shape.
DEVICE = (
    '("ok" ((-1.0 -0.5) (1.25 0.75)) "fixture_fet" '
    '(("wf" "string" "\\"440n\\"") ("nf" "int" "1")) '
    '(("g" "input" (("P0" "rect" "POLY" "drawing" ((0 -0.25) (0.25 0))) '
    '("P1" "rect" "POLY" "drawing" ((0 0.5) (0.25 0.75))))) '
    '("b" "inputOutput" nil)) '
    '(("rect" "POLY" "drawing" 0 ((0 -0.25) (0.25 0.75))) '
    '("polygon" "DIFF" "drawing" 1 ((-1.0 -0.5) (1.25 -0.5) (1.25 0.5))) '
    '("path" "MET1" "drawing" 0 ((0 0) (1 0)) 0.1 "truncateExtend") '
    '("label" "MET1" "pin" 0 (0.5 0) "D")))'
)


def test_parse_device_layout_converts_nested_numbers() -> None:
    read = reader.parse_device_layout(DEVICE)
    assert read["bbox"] == [[-1.0, -0.5], [1.25, 0.75]]
    assert read["parameters"] == [
        {"name": "wf", "type": "string", "value": "440n"},
        {"name": "nf", "type": "int", "value": 1},
    ]
    gate, bulk = read["terminals"]
    assert [pin["box"] for pin in gate["pins"]] == [[[0.0, -0.25], [0.25, 0.0]], [[0.0, 0.5], [0.25, 0.75]]]
    assert bulk == {"name": "b", "direction": "inputOutput", "pins": []}
    kinds = [shape["kind"] for shape in read["shapes"]]
    assert kinds == ["rect", "polygon", "path", "label"]
    assert read["shapes"][1]["depth"] == 1
    assert read["shapes"][2]["width"] == 0.1
    assert read["shapes"][3] == {"kind": "label", "layer": "MET1", "purpose": "pin", "depth": 0, "at": [0.5, 0.0], "text": "D"}


def test_parse_device_layout_keeps_a_failed_read() -> None:
    assert reader.parse_device_layout('("instance_failed")') == {"read": "instance_failed", "detail": []}
    record = reader.evaluation_record(
        reader.parse_device_layout('("skill_error" "boom")'), name="pcell_default", requested={}, cdf_parameters=[]
    )
    assert record["status"] == "failed"
    assert record["messages"] == ["boom"]


def test_status_evaluated_for_drawn_geometry() -> None:
    record = reader.evaluation_record(
        reader.parse_device_layout(DEVICE),
        name="pcell_default",
        requested={},
        cdf_parameters=[{"name": "wf", "default": "0.44u"}, {"name": "nf", "default": "1"}],
    )
    assert record["status"] == "evaluated"
    assert record["lpps"] == [["DIFF", "drawing"], ["MET1", "drawing"], ["MET1", "pin"], ["POLY", "drawing"]]
    assert [group["layer"] for group in record["layers"]] == ["DIFF", "MET1", "MET1", "POLY"]
    assert record["max_depth"] == 1
    assert all(row["equal"] for row in record["cdf_default_check"])


def test_status_refused_on_a_marker_label() -> None:
    shapes = [
        {"kind": "label", "layer": "marker", "purpose": "warning", "text": "Restricted by option"},
        {"kind": "rect", "layer": "marker", "purpose": "warning", "box": [[0, 0], [1, 1]]},
    ]
    assert reader.evaluation_status(shapes) == {
        "status": "refused", "reason": "label_on_marker_layer", "messages": ["Restricted by option"],
    }


def test_status_refused_when_only_labels_are_drawn() -> None:
    shapes = [{"kind": "label", "layer": "note", "purpose": "drawing", "text": "nothing drawn"}]
    status = reader.evaluation_status(shapes)
    assert status["status"] == "refused"
    assert status["reason"] == "no_non_marker_shapes"
    assert status["messages"] == ["nothing drawn"]


def test_status_empty_and_custom_marker_layer() -> None:
    assert reader.evaluation_status([])["status"] == "empty"
    shapes = [
        {"kind": "rect", "layer": "DIFF", "purpose": "drawing", "box": [[0, 0], [1, 1]]},
        {"kind": "label", "layer": "warn", "purpose": "drawing", "text": "bad"},
    ]
    assert reader.evaluation_status(shapes)["status"] == "evaluated"
    assert reader.evaluation_status(shapes, marker_layer="WARN")["status"] == "refused"


def test_cdf_default_check_compares_numbers_by_value_and_booleans_by_flag() -> None:
    rows = reader.cdf_default_check(
        [{"name": "w", "default": "440n"}, {"name": "strap", "default": True}, {"name": "gc", "default": None}],
        [
            {"name": "w", "type": "string", "value": "0.44u"},
            {"name": "strap", "type": "boolean", "value": "TRUE"},
            {"name": "gc", "type": "boolean", "value": "FALSE"},
            {"name": "pcell_only", "type": "string", "value": "x"},
        ],
    )
    assert [(row["name"], row["equal"]) for row in rows] == [("w", True), ("strap", True), ("gc", True)]


def test_capture_device_runs_defaults_then_explicit_sets() -> None:
    class Result:
        def __init__(self, output: str) -> None:
            self.output, self.errors = output, []

    class Client:
        def __init__(self) -> None:
            self.calls: list[str] = []

        def execute_skill(self, skill: str, timeout: int) -> Result:
            self.calls.append(skill)
            if "cdfGetBaseCellCDF" in skill:
                return Result('("ok" (("wf" "Width" "string" "\\"440n\\"" nil)))')
            return Result(DEVICE)

    client = Client()
    record = reader.capture_device(
        client,
        pdk_library="fixture_pdk",
        cell="fixture_fet",
        **SCRATCH,
        parameter_sets=[{"name": "wide", "values": {"wf": "1u"}}, {"name": "bad", "values": {"zz": 1}}],
    )
    assert [item["name"] for item in record["evaluations"]] == ["pcell_default", "wide", "bad"]
    assert [item["status"] for item in record["evaluations"]] == ["evaluated", "evaluated", "failed"]
    assert record["status"] == "evaluated"
    assert 'list(list("wf" "string" "1u"))' in client.calls[2]
    assert len(client.calls) == 3
