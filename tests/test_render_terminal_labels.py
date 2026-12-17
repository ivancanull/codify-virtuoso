"""Ensure schematic rendering uses the project-owned generic label builder."""

from __future__ import annotations

import inspect

from codify_virtuoso.cadence import render
from codify_virtuoso.cadence.terminal_labels import schematic_label_instance_term


def test_renderer_uses_project_terminal_label_builder() -> None:
    assert render.schematic_label_instance_term is schematic_label_instance_term


def test_renderer_uses_only_the_project_builder_arguments() -> None:
    source = inspect.getsource(render.render)

    assert 'direction=terminal_plan[(inst["name"], term)]' in source
    assert "plan_terminal_directions(" in source
    assert "read_terminal_positions(" in source
    assert "read_terminal_directions(" not in source
    assert "cosmetic=\"clean\"" not in source
    assert "bind_label_to_wire=True" not in source


def test_renderer_records_each_cadence_check_and_save_gate() -> None:
    source = inspect.getsource(render.render)
    helper_source = inspect.getsource(render._run_checked_schematic_transaction)

    assert 'progress["cadence_check_and_save"] = []' in source
    assert '"transaction": "create_instances"' in source
    assert '"transaction": "label_and_port"' in source
    assert "schematic_check()" in helper_source
    assert "save_current_cellview()" in helper_source
    assert "Cadence schCheck warning(s)" in helper_source


def test_renderer_skips_stub_labels_for_successful_direct_routes() -> None:
    source = inspect.getsource(render.render)

    assert 'if (inst["name"], term) in direct_endpoints:' in source
    assert 'if route["status"] == "direct":' in source
    assert "schematic_create_routed_wire" in source


def test_renderer_only_reads_route_boxes_for_explicit_hybrid_mode() -> None:
    source = inspect.getsource(render.render)

    assert 'mode = routing_mode(manifest)' in source
    assert 'elif mode == "hybrid":' in source
    assert 'explicit_routing_commands(manifest["routing"])' in source
    assert '"stub_direction": terminal_plan[(item["instance"], item["terminal"])]' in source
    assert 'route_plan = plan_hybrid_routes(manifest, {})' in source


def test_renderer_retains_structured_netlist_evidence() -> None:
    source = inspect.getsource(render.render)

    assert 'progress["netlist"] = {' in source
    assert '"netlist_path": str(netlist_path)' in source
