"""Create and verify a complete OA schematic from one placed manifest."""

from __future__ import annotations

import copy
import json
from decimal import Decimal, InvalidOperation
from pathlib import Path
import re
from typing import Any

from .device_reader import read_device, require_identifier
from .maestro_multi_analysis import declared_switch_view_list, validate_switch_view_list
from .placement_clearance import (
    check_placed_bboxes,
    placed_master_bboxes,
    placement_clearance_contract,
    saved_instance_bboxes,
)
from .schematic_geometry import read_schematic_geometry, validate_saved_geometry
from ..manifest_contract import validate_instance_net_name_disjoint, validate_port_net_identity
from .terminal_labels import (
    plan_terminal_directions,
    read_terminal_positions,
    schematic_label_instance_term,
)
from .explicit_routing import compare_explicit_geometry, explicit_routing_commands
from .schematic_routing import (
    plan_hybrid_routes,
    routing_mode,
    schematic_create_routed_wire,
    terminal_outward_direction,
)


_NUMERIC_RANGE = re.compile(r"^([^<>\s]+)<(\d+):(\d+)>$")
_NUMERIC_BIT = re.compile(r"^([^<>\s]+)<(\d+)>$")
_NUMERIC_REPEAT = re.compile(r"^<\*(\d+)>([^<>\s]+)$")
_TEMPLATE_RANGE = re.compile(r"^([^<>\s]+)<([^:<>]+):([^<>]+)>$")
_TEMPLATE_BIT = re.compile(r"^([^<>\s]+)<([^<>]+)>$")
_TEMPLATE_REPEAT = re.compile(r"^<\*\(([^()]+)\)>([^<>\s]+)$")
_STRUCTURAL_INDEX = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)(?:-(\d+))?$")


def _structural_parameter_specs(manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    raw = manifest.get("structural_parameters", {})
    if not isinstance(raw, dict):
        raise ValueError("structural_parameters must be an object")
    specs: dict[str, dict[str, Any]] = {}
    for name, spec in raw.items():
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name) or not isinstance(spec, dict):
            raise ValueError("structural_parameters must use identifier names and object specifications")
        if set(spec) != {"type", "minimum"} or spec["type"] != "integer":
            raise ValueError(f"structural parameter {name} requires type=integer and minimum")
        minimum = spec["minimum"]
        if isinstance(minimum, bool) or not isinstance(minimum, int):
            raise ValueError(f"structural parameter {name} minimum must be an integer")
        specs[name] = {"type": "integer", "minimum": minimum}
    return specs


def _evaluate_structural_index(expression: str, values: dict[str, int]) -> int:
    if expression.isdigit():
        return int(expression)
    match = _STRUCTURAL_INDEX.fullmatch(expression)
    if not match or match.group(1) not in values:
        raise ValueError(f"unsupported structural index expression: {expression}")
    value = values[match.group(1)] - int(match.group(2) or 0)
    if value < 0:
        raise ValueError(f"structural index expression is negative: {expression}")
    return value


def _elaborate_bundle_expression(expression: str, values: dict[str, int]) -> str:
    match = _TEMPLATE_REPEAT.fullmatch(expression)
    if match:
        count = _evaluate_structural_index(match.group(1), values)
        return f"<*{count}>{match.group(2)}"
    match = _TEMPLATE_RANGE.fullmatch(expression)
    if match:
        start = _evaluate_structural_index(match.group(2), values)
        end = _evaluate_structural_index(match.group(3), values)
        return f"{match.group(1)}<{start}:{end}>"
    match = _TEMPLATE_BIT.fullmatch(expression)
    if match:
        index = _evaluate_structural_index(match.group(2), values)
        return f"{match.group(1)}<{index}>"
    if "<" in expression or ">" in expression:
        raise ValueError(f"unsupported template bundle expression: {expression}")
    return expression


def elaborate_structural_manifest(manifest: dict[str, Any], values: dict[str, int]) -> dict[str, Any]:
    """Resolve declared integer structure parameters into numeric OA bundles."""
    specs = _structural_parameter_specs(manifest)
    missing = sorted(set(specs) - set(values))
    unknown = sorted(set(values) - set(specs))
    if missing or unknown:
        raise ValueError(f"structural parameter binding mismatch: missing={missing}, unknown={unknown}")
    for name, value in values.items():
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"structural parameter {name} must be an integer")
        if value < specs[name]["minimum"]:
            raise ValueError(f"structural parameter {name} must be >= {specs[name]['minimum']}")

    elaborated = copy.deepcopy(manifest)
    elaborated["structural_parameter_values"] = dict(sorted(values.items()))
    nets: dict[str, Any] = {}
    for name, metadata in manifest["nets"].items():
        concrete_name = _elaborate_bundle_expression(name, values)
        if concrete_name in nets:
            raise ValueError(f"structural elaboration produced duplicate net: {concrete_name}")
        nets[concrete_name] = copy.deepcopy(metadata)
    elaborated["nets"] = nets
    for instance in elaborated["instances"]:
        instance["name"] = _elaborate_bundle_expression(instance["name"], values)
        instance["terms"] = {
            terminal: _elaborate_bundle_expression(net, values)
            for terminal, net in instance["terms"].items()
        }
    for port in elaborated["ports"].values():
        port["net"] = _elaborate_bundle_expression(port["net"], values)
    validate_manifest(elaborated)
    return elaborated


def validate_structural_manifest(manifest: dict[str, Any]) -> None:
    """Validate a symbolic template at its declared minimum coordinate."""
    specs = _structural_parameter_specs(manifest)
    if not specs:
        validate_manifest(manifest)
        return
    elaborate_structural_manifest(manifest, {name: spec["minimum"] for name, spec in specs.items()})


def expand_numeric_bundle(expression: str, *, allow_repetition: bool = True) -> list[str]:
    """Expand the numeric OA bundle forms supported by schema 0.2."""
    if not isinstance(expression, str) or not expression:
        raise ValueError("bundle expression must be a non-empty string")
    match = _NUMERIC_RANGE.fullmatch(expression)
    if match:
        base, start_text, end_text = match.groups()
        start, end = int(start_text), int(end_text)
        if end < start:
            raise ValueError(f"numeric bundle range must be ascending: {expression}")
        return [f"{base}<{index}>" for index in range(start, end + 1)]
    match = _NUMERIC_BIT.fullmatch(expression)
    if match:
        return [expression]
    match = _NUMERIC_REPEAT.fullmatch(expression)
    if match:
        if not allow_repetition:
            raise ValueError(f"repetition is not valid for an instance name: {expression}")
        count, name = int(match.group(1)), match.group(2)
        if count < 1:
            raise ValueError(f"numeric repetition count must be positive: {expression}")
        return [name] * count
    if "<" in expression or ">" in expression:
        raise ValueError(f"unsupported or symbolic bundle expression: {expression}")
    return [expression]


def _expanded_instance_terms(instance: dict[str, Any]) -> tuple[list[str], dict[str, list[str]]]:
    names = expand_numeric_bundle(instance["name"], allow_repetition=False)
    terms = {terminal: expand_numeric_bundle(net) for terminal, net in instance["terms"].items()}
    mismatched = {terminal: len(nets) for terminal, nets in terms.items() if len(nets) != len(names)}
    if mismatched:
        raise ValueError(
            f"{instance['name']} bundle width {len(names)} differs from terminal widths {mismatched}"
        )
    return names, terms


def _spectre_identifier(identifier: str) -> str:
    """Remove Spectre's one-or-more backslashes before bus delimiters."""
    return re.sub(r"\\+([<>])", r"\1", identifier)


# Every command of a transaction reaches Cadence as one generated SKILL file.
# That file has a practical size limit: a 679-instance extracted view needs
# about 1400 terminal-label commands, and the load of the whole file fails
# outright, naming a line near its end.  A transaction is therefore sent as
# consecutive batches, each one separately checked and saved, rather than
# relaxing the check or the batch's own gate.
MAX_COMMANDS_PER_BATCH = 200


def _run_checked_schematic_transaction(
    client: Any,
    lib: str,
    cell: str,
    mode: str,
    commands: list[str],
    view: str = "schematic",
) -> dict[str, Any]:
    """Run documented schCheck plus dbSave and promote Bridge warnings to errors."""
    from virtuoso_bridge.virtuoso.ops import open_cell_view, save_current_cellview
    from virtuoso_bridge.virtuoso.schematic import schematic_check

    batches = [
        commands[start : start + MAX_COMMANDS_PER_BATCH]
        for start in range(0, len(commands), MAX_COMMANDS_PER_BATCH)
    ] or [[]]

    for index, batch in enumerate(batches):
        # Only the first batch may create or truncate the target; every later
        # batch appends to what its predecessor already checked and saved.
        batch_mode = mode if index == 0 else "a"
        response = client.execute_operations(
            [
                # The view name is free, but the viewType is always schematic;
                # the bridge would otherwise infer the viewType from the name.
                open_cell_view(lib, cell, view=view, view_type="schematic", mode=batch_mode),
                *batch,
                schematic_check(),
                save_current_cellview(),
            ],
            timeout=60,
        )
        errors = list(getattr(response, "errors", []))
        status = str(getattr(response, "status", ""))
        if errors or status != "ExecutionStatus.SUCCESS" and status != "success":
            detail = errors[0] if errors else f"unexpected operation status: {status}"
            raise RuntimeError(f"Cadence schCheck/dbSave failed: {detail}")
        warnings = list(getattr(response, "warnings", []))
        if warnings:
            raise RuntimeError(f"Cadence schCheck warning(s): {warnings}")

    return {
        "check": "schCheck",
        "save": "dbSave",
        "warnings": [],
        "status": "passed",
        "batches": len(batches),
    }


def _target_exists(client: Any, lib: str, cell: str, view: str = "schematic") -> bool:
    require_identifier(lib, "library")
    require_identifier(cell, "cell")
    require_identifier(view, "view")
    result = client.execute_skill(f'if(ddGetObj("{lib}" "{cell}" "{view}") "t" "nil")')
    if result.errors:
        raise RuntimeError(f"target lookup failed: {result.errors}")
    return str(result.output or "").strip().strip('"') == "t"


def connection_term_order(
    symbol_terminals: list[str], cdf_term_order: list[str], manifest_term_order: list[str]
) -> list[str]:
    """Choose physical symbol terminals, excluding CDF-only control pins."""
    return cdf_term_order if set(cdf_term_order) == set(symbol_terminals) else manifest_term_order


def _port_stub(pin: str, net: str, xy: list[float], orientation: str) -> str:
    from virtuoso_bridge.virtuoso.ops import escape_skill_string, skill_point

    x, y = xy
    dx = -0.5 if orientation == "R0" else 0.5
    return (
        "let((rbWire rbWireObj rbEnd) "
        f"rbEnd = {skill_point(x + dx, y)} "
        f'rbWire = schCreateWire(cv "route" "full" list({skill_point(x, y)} rbEnd) 0 0 0 nil nil) '
        "rbWireObj = if(listp(rbWire) car(rbWire) rbWire) "
        f'when(rbWireObj schCreateWireLabel(cv rbWireObj rbEnd "{escape_skill_string(net)}" '
        '"lowerCenter" "R0" "stick" 0.0625 nil)))'
    )


def _resolved_params(params: dict[str, Any]) -> dict[str, str]:
    return {
        name: str(value["variable"] if isinstance(value, dict) else value)
        for name, value in params.items()
    }


def _cdf_values_equivalent(expected: str, observed: str) -> bool:
    """Accept the unambiguous k/K engineering-suffix canonicalization only."""
    if expected == observed:
        return True
    if not expected.endswith(("k", "K")) or not observed.endswith(("k", "K")):
        return False
    try:
        return Decimal(expected[:-1]) == Decimal(observed[:-1])
    except InvalidOperation:
        return False


def _cdf_params(
    instance: str,
    params: dict[str, Any],
    *,
    run_callbacks: bool = True,
) -> str:
    """Set CDF values and run their callbacks in the writer transaction."""
    from virtuoso_bridge.virtuoso.ops import escape_skill_string

    resolved = _resolved_params(params)
    if not resolved:
        return "t"
    parameter_names = " ".join(
        f'"{escape_skill_string(name)}"' for name in resolved
    )
    if not run_callbacks:
        direct_assignments = " ".join(
            f'p = get(rbCDF "{escape_skill_string(name)}") '
            f'unless(p error("unknown CDF parameter: {escape_skill_string(name)}")) '
            f'p~>value = "{escape_skill_string(value)}" '
            for name, value in resolved.items()
        )
        return (
            "let((rbInst rbCDF p) "
            f'rbInst = car(setof(x cv~>instances x~>name == "{escape_skill_string(instance)}")) '
            'unless(rbInst error("instance not found for parameter update")) '
            "rbCDF = cdfGetInstCDF(rbInst) "
            'unless(rbCDF error("instance has no CDF")) '
            f"{direct_assignments} t)"
        )
    assignments = " ".join(
        f'p = get(rbCellCDF "{escape_skill_string(name)}") '
        f'unless(p error("unknown CDF parameter: {escape_skill_string(name)}")) '
        f'p~>value = "{escape_skill_string(value)}" '
        for name, value in resolved.items()
    )
    return (
        "let((rbInst rbCDF rbCellCDF rbSaved rbName rbCallback p cdfgData cdfgForm) "
        f'rbInst = car(setof(x cv~>instances x~>name == "{escape_skill_string(instance)}")) '
        'unless(rbInst error("instance not found for parameter update")) '
        "rbCDF = cdfGetInstCDF(rbInst) "
        'unless(rbCDF error("instance has no CDF")) '
        "rbCellCDF = cdfGetCellCDF(ddGetObj(rbInst~>libName rbInst~>cellName)) "
        'unless(rbCellCDF error("cell CDF unavailable for parameter callback")) '
        "rbSaved = makeTable('rbSaved) "
        "foreach(p rbCellCDF~>parameters setarray(rbSaved p~>name p~>value)) "
        "foreach(p rbCellCDF~>parameters "
        "when(get(rbCDF p~>name) putpropq(p get(rbCDF p~>name)~>value value))) "
        "cdfgData = rbCellCDF cdfgForm = rbCellCDF "
        f"{assignments} "
        f"foreach(rbName list({parameter_names}) "
        "p = get(rbCellCDF rbName) rbCallback = p~>callback "
        "when(rbCallback && rbCallback != \"\" errset(evalstring(rbCallback) t))) "
        "cdfUpdateInstParam(rbInst) "
        "foreach(p rbCellCDF~>parameters putpropq(p arrayref(rbSaved p~>name) value)) t)"
    )


def _port_net_read_skill(lib: str, cell: str, view: str = "schematic") -> str:
    require_identifier(lib, "library")
    require_identifier(cell, "cell")
    require_identifier(view, "view")
    return f'''let((cv out)
  cv = dbOpenCellViewByType("{lib}" "{cell}" "{view}" "schematic" "r")
  unless(cv error("cannot open saved schematic for port-net readback"))
  out = ""
  foreach(term cv~>terminals
    out = strcat(out sprintf(nil "%s|%s\\n" term~>name if(term~>net term~>net~>name ""))))
  dbClose(cv)
  out)'''


def _read_port_nets(client: Any, lib: str, cell: str, view: str = "schematic") -> dict[str, str]:
    result = client.execute_skill(_port_net_read_skill(lib, cell, view), timeout=30)
    if result.errors:
        raise RuntimeError(f"saved OA port-net readback failed: {result.errors}")
    text = str(result.output or "").strip()
    if text.startswith('"'):
        text = json.loads(text)
    observed: dict[str, str] = {}
    for row in text.splitlines():
        name, separator, net = row.partition("|")
        if not separator or not name:
            raise RuntimeError(f"unexpected port-net readback row: {row!r}")
        observed[name] = net
    return observed


def read_named_schematic_view(
    client: Any, lib: str, cell: str, view: str = "schematic", *, all_parameters: bool = True
) -> dict[str, Any]:
    """Read one schematic-type cellview by its explicit view name.

    The bridge reader hardcodes the "schematic" view in its dbOpenCellViewByType
    call and exposes no view argument, so the view is substituted for the
    duration of this single read rather than forking the shared reader.

    ``all_parameters`` reads every CDF parameter.  Without it the Bridge's
    default filter applies, which keeps the meaningful device parameters and
    drops read-only, derived and annotation entries -- the choice for a caller
    that writes the parameters back into SKILL, where a value such as
    ``par='iPar("m")'`` does not survive.
    """
    from virtuoso_bridge.virtuoso.schematic import reader as _reader

    require_identifier(view, "view")
    filters = {"param_filters": None} if all_parameters else {}

    if view == "schematic":
        return client.schematic.read(lib, cell, include_positions=True, **filters)

    native = _reader._build_cellview_read_skill

    def build_for_view(template, lib_name, cell_name):
        return native(template, lib_name, cell_name).replace(
            '"schematic" "schematic" "r"', f'"{view}" "schematic" "r"'
        )

    _reader._build_cellview_read_skill = build_for_view
    try:
        return _reader.read_schematic(client, lib, cell, include_positions=True, **filters)
    finally:
        _reader._build_cellview_read_skill = native


# View names such as "cmos.sch" carry a dot, which plain OA identifiers exclude.
SWITCH_VIEW = re.compile(r"^[A-Za-z0-9_.]+$")


def _export_netlist_with_switch_view_list(
    client: Any, lib: str, cell: str, output_dir: Path, view: str, views: list[str] | None
) -> dict[str, Any]:
    """Export one netlist, resolving sub-cells through an explicit switch view list.

    The OCEAN netlister takes the top view from design() but resolves every
    sub-cell through spectre.envOpts switchViewList, so a non-default view
    hierarchy needs the list set for this export and restored afterwards.
    """
    if views is None:
        return client.schematic.export_netlist(lib, cell, output_dir, view=view)
    if any(not SWITCH_VIEW.fullmatch(name) for name in views):
        raise ValueError(f"switch view names must be OA view names: {views}")
    original = client.execute_skill('envGetVal("spectre.envOpts" "switchViewList")', timeout=30)
    if getattr(original, "errors", None) or not str(original.output or "").startswith('"'):
        raise RuntimeError(f"cannot read the current switchViewList: {original.errors or original.output}")
    written = client.execute_skill(
        f'envSetVal("spectre.envOpts" "switchViewList" \'string "{" ".join(views)}")', timeout=30
    )
    if getattr(written, "errors", None) or str(written.output) != "t":
        raise RuntimeError(f"switchViewList write failed: {written.errors or written.output}")
    try:
        return client.schematic.export_netlist(lib, cell, output_dir, view=view)
    finally:
        restored = client.execute_skill(
            f'envSetVal("spectre.envOpts" "switchViewList" \'string {original.output})', timeout=30
        )
        if getattr(restored, "errors", None) or str(restored.output) != "t":
            raise RuntimeError(f"switchViewList restore failed: {restored.errors or restored.output}")


def read_saved_schematic(
    client: Any, lib: str, cell: str, view: str = "schematic"
) -> dict[str, Any]:
    """Read saved OA topology, placement, CDF values, and port-net bindings."""
    require_identifier(lib, "library")
    require_identifier(cell, "cell")
    require_identifier(view, "view")
    return {
        "target": {"library": lib, "cell": cell, "view": view},
        "readback": read_named_schematic_view(client, lib, cell, view),
        "port_nets": _read_port_nets(client, lib, cell, view),
    }


def check_netlist_connectivity(
    netlist_text: str,
    manifest: dict[str, Any],
    term_orders: dict[str, list[str]],
) -> dict[str, list[str]]:
    def canonical_net_name(name: str) -> str:
        # Spectre canonicalizes the global schematic ground net to node zero.
        return "0" if name == "gnd!" else name

    lines: dict[str, list[list[str]]] = {}
    for match in re.finditer(r"(?m)^\s*(\S+)\s*\(([^)]*)\)", netlist_text):
        name = _spectre_identifier(match.group(1))
        nodes = [
            _spectre_identifier(node)
            for node in match.group(2).split()
            if not re.fullmatch(r"\\+", node)
        ]
        lines.setdefault(name, []).append(nodes)

    observed: dict[str, list[str]] = {}
    for inst in manifest["instances"]:
        instance_names, expanded_terms = _expanded_instance_terms(inst)
        order = term_orders[inst["name"]]
        for index, instance_name in enumerate(instance_names):
            matches = lines.get(instance_name, [])
            if not matches:
                if inst.get("spectre_elides"):
                    observed[instance_name] = []
                    continue
                raise RuntimeError(f"netlist is missing instance line: {instance_name}")
            # Child subcircuits precede the top level, so the last occurrence
            # with this concrete name belongs to the manifest-owned cell.
            nodes = matches[-1]
            expected = [canonical_net_name(expanded_terms[term][index]) for term in order]
            if nodes != expected:
                raise RuntimeError(
                    f"netlist connectivity differs for {instance_name}: expected {expected}, observed {nodes}"
                )
            observed[instance_name] = nodes
    return observed


def _validate_port_stub_hazards(manifest: dict[str, Any]) -> None:
    """Reject different-net port stubs that would create a physical short."""
    stubs: list[tuple[str, str, float, float, float]] = []
    for name, port in manifest["ports"].items():
        x, y = (float(value) for value in port["placement"]["xy"])
        # Keep this geometry identical to _port_stub().
        endpoint_x = x - 0.5 if port["placement"]["orientation"] == "R0" else x + 0.5
        stubs.append((name, port["net"], y, min(x, endpoint_x), max(x, endpoint_x)))
    for index, (name, net, y, left, right) in enumerate(stubs):
        for other_name, other_net, other_y, other_left, other_right in stubs[index + 1 :]:
            if net == other_net or y != other_y:
                continue
            if max(left, other_left) <= min(right, other_right):
                raise ValueError(
                    "port stubs for different nets overlap: "
                    f"{name} ({net}) and {other_name} ({other_net})"
                )


def validate_manifest(manifest: dict[str, Any]) -> None:
    if manifest.get("schema_version") != "0.2":
        raise ValueError("renderer requires schema_version 0.2")
    if manifest.get("manifest_level") != "schematic":
        raise ValueError("renderer requires manifest_level schematic")
    # The view name is free, but it must be a schematic-type view: the renderer
    # always opens it with the "schematic" viewType.
    require_identifier(manifest.get("view", ""), "view")
    placement_clearance_contract(manifest)
    routing_mode(manifest)
    validate_switch_view_list(manifest)
    require_identifier(manifest["library"], "library")
    require_identifier(manifest["cell"], "cell")
    literal_nets = list(manifest["nets"])
    nets = {net for expression in literal_nets for net in expand_numeric_bundle(expression)}
    declared_variables = manifest.get("variables", [])
    variables = set(declared_variables)
    if len(variables) != len(declared_variables):
        raise ValueError("variables must be unique")
    endpoint_counts = {net: 0 for net in nets}
    names: set[str] = set()
    for inst in manifest["instances"]:
        instance_names, expanded_terms = _expanded_instance_terms(inst)
        duplicates = names.intersection(instance_names)
        if duplicates:
            raise ValueError(f"duplicate instance: {sorted(duplicates)}")
        names.update(instance_names)
        referenced_nets = {net for values in expanded_terms.values() for net in values}
        if referenced_nets - nets:
            raise ValueError(f"{inst['name']} references an undeclared net")
        for values in expanded_terms.values():
            for net in values:
                endpoint_counts[net] += 1
        placement = inst.get("placement")
        if not isinstance(placement, dict) or "xy" not in placement or "orientation" not in placement:
            raise ValueError(f"{inst['name']} requires placement.xy and placement.orientation")
        xy = placement["xy"]
        if len(xy) != 2 or any(round(float(v) / 0.0625) * 0.0625 != float(v) for v in xy):
            raise ValueError(f"{inst['name']} placement is not on the 0.0625 grid")
        for value in inst.get("params", {}).values():
            if isinstance(value, dict):
                if set(value) != {"variable"}:
                    raise ValueError(f"{inst['name']} has an invalid variable binding")
                if value["variable"] not in variables:
                    raise ValueError(f"{inst['name']} references an undeclared variable")
        if "spectre_term_order" in inst:
            order = inst["spectre_term_order"]
            if not isinstance(order, list) or set(order) != set(inst["terms"]) or len(order) != len(set(order)):
                raise ValueError(f"{inst['name']} requires a complete unique spectre_term_order")
        if inst.get("spectre_elides"):
            if inst.get("params") or len(inst["terms"]) != 1 or set(inst["terms"].values()) != {"gnd!"}:
                raise ValueError(
                    f"{inst['name']} may set spectre_elides only for an unparameterized one-terminal gnd! primitive"
                )
    for name, port in manifest["ports"].items():
        port_nets = expand_numeric_bundle(port["net"])
        if len(port_nets) != 1:
            raise ValueError(f"port {name} must bind exactly one scalar net")
        if port_nets[0] not in nets:
            raise ValueError(f"port {name} references an undeclared net")
        endpoint_counts[port_nets[0]] += 1
        placement = port.get("placement")
        if not isinstance(placement, dict) or "xy" not in placement or "orientation" not in placement:
            raise ValueError(f"port {name} requires placement.xy and placement.orientation")
        xy = placement["xy"]
        if len(xy) != 2 or any(round(float(v) / 0.0625) * 0.0625 != float(v) for v in xy):
            raise ValueError(f"port {name} placement is not on the 0.0625 grid")
    dangling = sorted(net for net, count in endpoint_counts.items() if count < 2)
    if dangling:
        raise ValueError(f"nets require at least two endpoints: {dangling}")
    validate_port_net_identity(manifest)
    validate_instance_net_name_disjoint(manifest)
    if routing_mode(manifest) != "explicit":
        _validate_port_stub_hazards(manifest)


def render(
    client: Any,
    manifest: dict[str, Any],
    evidence_dir: Path,
    *,
    allowed_oa_root: Path,
    expected_technology_library: str,
    progress: dict[str, Any],
    overwrite: bool = False,
) -> dict[str, Any]:
    from virtuoso_bridge.virtuoso.schematic import (
        schematic_create_inst_by_master_name,
        schematic_create_pin,
    )
    validate_manifest(manifest)
    lib, cell = manifest["library"], manifest["cell"]
    view = manifest["view"]
    progress["stage"] = "preflight_library"
    library = client.library.get(lib)
    library_path = Path(library.path)
    progress["library"] = {
        "name": library.name,
        "path": library.path,
        "technology_library": library.technology_library,
    }
    if library_path != allowed_oa_root:
        raise RuntimeError(f"target library path is not the configured OA root: {library_path}")
    if library.technology_library != expected_technology_library:
        raise RuntimeError(
            f"target technology mismatch: expected {expected_technology_library}, observed {library.technology_library}"
        )
    progress["stage"] = "preflight_target"
    target_exists = _target_exists(client, lib, cell, view)
    if target_exists and not overwrite:
        raise FileExistsError(f"refusing to overwrite {lib}/{cell}/schematic")
    master_interfaces: dict[str, dict[str, Any]] = {}
    term_orders: dict[str, list[str]] = {}
    progress["cadence_check_and_save"] = []
    progress["stage"] = "preflight_masters"
    for inst in manifest["instances"]:
        key = f"{inst['lib']}/{inst['cell']}/{inst['view']}"
        if key not in master_interfaces:
            device = read_device(client, inst["lib"], inst["cell"], inst["view"])
            master_interfaces[key] = {
                "terminals": [term["name"] for term in device["symbol"]["terminals"]],
                "selection_boxes": device["symbol"]["selection_boxes"],
                "cdf_parameters": [param["name"] for param in device["cdf"]["parameters"]],
                "spectre_term_order": device["cdf"]["spectre"]["term_order"],
            }
        interface = master_interfaces[key]
        if set(inst["terms"]) - set(interface["terminals"]):
            raise ValueError(f"{inst['name']} uses unknown terminals")
        if set(inst.get("params", {})) - set(interface["cdf_parameters"]):
            raise ValueError(f"{inst['name']} uses unknown CDF parameters")
        cdf_order = list(interface["spectre_term_order"])
        symbol_terms = set(interface["terminals"])
        # Some analogLib CDFs include simulator-only control terminals (for
        # example vsource P1/M1/P2/M2).  They are not schematic wires or
        # netlist nodes, so only use a CDF order that exactly matches the
        # instantiated symbol interface.
        order = connection_term_order(
            list(interface["terminals"]), cdf_order, list(inst.get("spectre_term_order", []))
        )
        if not order:
            raise ValueError(f"{inst['name']} master has no CDF Spectre terminal order; manifest must declare spectre_term_order")
        if set(order) != set(inst["terms"]):
            raise ValueError(f"{inst['name']} manifest terminals differ from Spectre term order")
        term_orders[inst["name"]] = order
    progress["master_interfaces"] = master_interfaces

    minimum_clearance = placement_clearance_contract(manifest)
    if minimum_clearance is not None:
        progress["stage"] = "preflight_instance_bbox_clearance"
        progress["placement_clearance"] = {
            "pre_render": check_placed_bboxes(
                placed_master_bboxes(manifest, master_interfaces),
                minimum=minimum_clearance,
                basis="transformed_master_selection_bbox",
            )
        }

    # Destructive replacement starts only after every read-only master and
    # placement preflight has passed.
    if target_exists:
        from .view_delete import delete_view

        progress["overwrite"] = {
            "requested": True,
            "target": {"library": lib, "cell": cell, "view": view},
        }
        progress["stage"] = "overwrite_existing_target"
        progress["overwrite"]["delete"] = delete_view(client, lib, cell, view)

    progress["stage"] = "create_instances_and_schcheck"
    instance_commands = []
    for inst in manifest["instances"]:
        x, y = inst["placement"]["xy"]
        instance_commands.append(
            schematic_create_inst_by_master_name(
                inst["lib"], inst["cell"], inst["view"], inst["name"], x, y, inst["placement"]["orientation"]
            )
        )
        instance_commands.append(_cdf_params(
            inst["name"], inst.get("params", {}), run_callbacks=inst["lib"] != "analogLib"
        ))
    progress["cadence_check_and_save"].append(
        {"transaction": "create_instances", **_run_checked_schematic_transaction(client, lib, cell, "w", instance_commands, view)}
    )
    progress["stage"] = "plan_terminal_directions"
    terminal_positions = read_terminal_positions(client, lib, cell, view)
    terminal_plan = plan_terminal_directions(
        terminal_positions,
        {inst["name"]: set(inst["terms"]) for inst in manifest["instances"]},
    )
    progress["terminal_positions"] = terminal_positions
    progress["terminal_direction_plan"] = {
        f"{instance}.{terminal}": direction
        for (instance, terminal), direction in sorted(terminal_plan.items())
    }
    mode = routing_mode(manifest)
    if mode == "explicit":
        route_plan = {"routes": []}
    elif mode == "hybrid":
        route_geometry = read_schematic_geometry(client, lib, cell, view)
        route_boxes = {item["name"]: item["bbox"] for item in route_geometry["instances"]}
        route_geometry["terminal_anchors"] = [
                {
                    **item,
                    "stub_direction": terminal_plan[(item["instance"], item["terminal"])],
                    "direction": terminal_outward_direction(
                        tuple(item["point"]), route_boxes[item["instance"]]
                    ),
                }
                for item in route_geometry["terminal_anchors"]
            ]
        progress["route_terminal_direction_plan"] = {
            f"{item['instance']}.{item['terminal']}": item["direction"]
            for item in route_geometry["terminal_anchors"]
        }
        route_plan = plan_hybrid_routes(manifest, route_geometry)
    else:
        # Keep the legacy all-stub path independent of new routing geometry.
        route_plan = plan_hybrid_routes(manifest, {})
    progress["route_plan"] = route_plan
    direct_endpoints = {
        (endpoint["instance"], endpoint["terminal"])
        for route in route_plan["routes"]
        if route["status"] == "direct"
        for endpoint in route["instance_endpoints"]
    }
    progress["stage"] = "label_and_port_schcheck"
    label_and_port_commands = []
    if mode == "explicit":
        # Placement-and-routing input: draw exactly the declared wires and labels.
        label_and_port_commands.extend(explicit_routing_commands(manifest["routing"]))
    for route in route_plan["routes"]:
        if route["status"] == "direct":
            label_and_port_commands.append(schematic_create_routed_wire(route))
    for inst in manifest["instances"] if mode != "explicit" else []:
        for term, net in inst["terms"].items():
            if (inst["name"], term) in direct_endpoints:
                continue
            label_and_port_commands.append(
                schematic_label_instance_term(
                    inst["name"], term, net,
                    direction=terminal_plan[(inst["name"], term)],
                )
            )
    for name, port in manifest["ports"].items():
        x, y = port["placement"]["xy"]
        label_and_port_commands.append(
            schematic_create_pin(name, x, y, port["placement"]["orientation"], direction=port["direction"])
        )
        if mode != "explicit":  # explicit routing draws its own wires to the pin
            label_and_port_commands.append(
                _port_stub(name, port["net"], port["placement"]["xy"], port["placement"]["orientation"])
            )
    progress["cadence_check_and_save"].append(
        {"transaction": "label_and_port", **_run_checked_schematic_transaction(client, lib, cell, "a", label_and_port_commands, view)}
    )

    progress["stage"] = "saved_oa_readback"
    saved = read_saved_schematic(client, lib, cell, view)
    readback = saved["readback"]
    observed_port_nets = saved["port_nets"]
    progress["readback"] = readback
    progress["port_nets"] = observed_port_nets
    progress["stage"] = "saved_geometry_validation"
    saved_geometry = read_schematic_geometry(client, lib, cell, view)
    progress["saved_geometry"] = saved_geometry
    progress["saved_geometry_validation"] = validate_saved_geometry(saved_geometry, route_plan)
    if mode == "explicit":
        progress["explicit_routing"] = compare_explicit_geometry(manifest["routing"], saved_geometry)
    if minimum_clearance is not None:
        progress["stage"] = "saved_instance_bbox_clearance"
        progress["placement_clearance"]["post_save"] = check_placed_bboxes(
            saved_instance_bboxes(readback),
            minimum=minimum_clearance,
            basis="saved_instance_bbox",
        )
    expected_terms = {inst["name"]: inst["terms"] for inst in manifest["instances"]}
    observed_terms = {inst["name"]: inst["terms"] for inst in readback["instances"]}
    if observed_terms != expected_terms:
        raise RuntimeError(f"saved OA topology differs: expected {expected_terms}, observed {observed_terms}")
    if set(readback["pins"]) != set(manifest["ports"]):
        raise RuntimeError("saved OA ports differ from manifest")
    expected_port_nets = {name: port["net"] for name, port in manifest["ports"].items()}
    if observed_port_nets != expected_port_nets:
        raise RuntimeError(
            f"saved OA port nets differ: expected {expected_port_nets}, observed {observed_port_nets}"
        )
    by_name = {inst["name"]: inst for inst in readback["instances"]}
    for inst in manifest["instances"]:
        expected_params = _resolved_params(inst.get("params", {}))
        observed_params = by_name[inst["name"]]["params"]
        mismatched = {
            name: {"expected": value, "observed": observed_params.get(name)}
            for name, value in expected_params.items()
            if not _cdf_values_equivalent(value, observed_params.get(name, ""))
        }
        if mismatched:
            raise RuntimeError(f"saved OA parameters differ for {inst['name']}: {mismatched}")
    progress["stage"] = "netlist_export"
    switch_views = declared_switch_view_list(manifest)
    exported = _export_netlist_with_switch_view_list(
        client, lib, cell, evidence_dir / "netlist", view, switch_views
    )
    netlist_path = Path(exported["input_file"])
    netlist_text = netlist_path.read_text(errors="replace")
    netlist_connectivity = check_netlist_connectivity(netlist_text, manifest, term_orders)
    missing_variables = [name for name in manifest["variables"] if name not in netlist_text]
    if missing_variables:
        raise RuntimeError(f"netlist is missing declared variable expressions: {missing_variables}")
    progress["netlist"] = {
        "input_file": str(netlist_path),
        "connectivity": netlist_connectivity,
        "switch_view_list": switch_views,
    }
    progress["spectre_term_orders"] = term_orders
    progress["stage"] = "verified"
    return {
        "status": "verified",
        "target": {"library": lib, "cell": cell, "view": view},
        "readback": readback,
        "port_nets": observed_port_nets,
        "netlist_connectivity": netlist_connectivity,
        "netlist_path": str(netlist_path),
    }
