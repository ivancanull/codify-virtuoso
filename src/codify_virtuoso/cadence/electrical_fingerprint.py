"""Partition-based OA and Spectre fingerprints for readable schematic copies."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
import re
from typing import Any


_NUMERIC_K = re.compile(r"^([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)[kK]$")


def _canonical_value(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _canonical_value(item) for key, item in sorted(value.items())}
    if isinstance(value, list):
        return [_canonical_value(item) for item in value]
    if not isinstance(value, str):
        return value
    match = _NUMERIC_K.fullmatch(value)
    if match is None:
        return value
    try:
        return {"numeric_k": str(Decimal(match.group(1)).normalize())}
    except InvalidOperation:
        return value


def _partitions(
    instance_terms: dict[str, dict[str, str]],
    ports: dict[str, dict[str, Any]],
    port_nets: dict[str, str],
) -> list[list[str]]:
    endpoints: dict[str, list[str]] = {}
    for instance, terms in instance_terms.items():
        for terminal, net in terms.items():
            endpoints.setdefault(net, []).append(f"instance:{instance}:{terminal}")
    for name in ports:
        endpoints.setdefault(port_nets[name], []).append(f"port:{name}")
    return sorted(sorted(values) for values in endpoints.values())


def oa_fingerprint(
    saved: dict[str, Any],
    term_orders: dict[str, list[str]],
    manifest: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Fingerprint saved OA while ignoring placement, top cell, and net spelling.

    When a manifest is supplied, compare its authoritative CDF parameter
    interface rather than non-netlisting defaults materialized by callbacks.
    """
    readback = saved["readback"]
    pins = readback["pins"]
    declared = {} if manifest is None else {
        item["name"]: set(item.get("params", {})) for item in manifest["instances"]
    }
    instances = []
    terms_by_instance: dict[str, dict[str, str]] = {}
    for instance in sorted(readback["instances"], key=lambda item: item["name"]):
        name = instance["name"]
        terms_by_instance[name] = instance["terms"]
        observed_parameters = instance.get("params", {})
        parameters = observed_parameters if manifest is None else {
            parameter: observed_parameters.get(parameter, {"missing_parameter": True})
            for parameter in sorted(declared[name])
        }
        instances.append({
            "name": name,
            "master": [instance["lib"], instance["cell"], instance["view"]],
            "terminal_order": list(term_orders[name]),
            "terminals": sorted(instance["terms"]),
            "parameters": _canonical_value(parameters),
        })
    return {
        "instances": instances,
        "ports": [
            {"name": name, "direction": pins[name]["direction"], "num_bits": int(pins[name]["numBits"])}
            for name in sorted(pins)
        ],
        "connectivity_partitions": _partitions(terms_by_instance, pins, saved["port_nets"]),
    }


def _canonical_net(name: str) -> str:
    return "0" if name == "gnd!" else name


def _spectre_identifier(name: str) -> str:
    return name[1:] if name.startswith("\\") else name


def parse_spectre_instance_bodies(text: str) -> dict[str, list[dict[str, Any]]]:
    """Read instance nodes and normalized body text without choosing hierarchy."""
    result: dict[str, list[dict[str, Any]]] = {}
    logical_lines = []
    pending = ""
    for physical_line in text.splitlines():
        stripped = physical_line.strip()
        pending = f"{pending} {stripped}".strip() if pending else stripped
        if pending.endswith("\\"):
            pending = pending[:-1].rstrip()
            continue
        logical_lines.append(pending)
        pending = ""
    if pending:
        logical_lines.append(pending)
    pattern = re.compile(r"^\s*(\S+)\s*\(([^)]*)\)\s*(.*?)\s*$")
    for line in logical_lines:
        match = pattern.match(line)
        if match is None:
            continue
        name = _spectre_identifier(match.group(1))
        nodes = [
            _spectre_identifier(node)
            for node in match.group(2).split()
            if not re.fullmatch(r"\\+", node)
        ]
        body = " ".join(match.group(3).split())
        body = re.sub(
            r"(?<![A-Za-z0-9_.])([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)[kK](?![A-Za-z0-9_])",
            lambda match: f"{Decimal(match.group(1)).normalize()}k",
            body,
        )
        result.setdefault(name, []).append({"nodes": nodes, "body": body})
    return result


def netlist_fingerprint(
    manifest: dict[str, Any],
    observed_connectivity: dict[str, list[str]],
    term_orders: dict[str, list[str]],
    instance_bodies: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    """Fingerprint the top-level instance partition in an exported Spectre deck."""
    terms_by_instance: dict[str, dict[str, str]] = {}
    instances = []
    for instance in sorted(manifest["instances"], key=lambda item: item["name"]):
        name = instance["name"]
        order = term_orders[name]
        nodes = observed_connectivity[name]
        if instance.get("spectre_elides"):
            body = "<spectre_elided>"
            terms_by_instance[name] = {}
        else:
            if len(nodes) != len(order):
                raise ValueError(f"netlist terminal count differs for {name}: {len(nodes)} != {len(order)}")
            matches = instance_bodies.get(name, [])
            if not matches:
                raise ValueError(f"netlist body is missing for {name}")
            body = matches[-1]["body"]
            terms_by_instance[name] = dict(zip(order, nodes))
        instances.append({"name": name, "terminal_order": list(order), "body": body})

    ports = manifest["ports"]
    port_nets = {name: _canonical_net(port["net"]) for name, port in ports.items()}
    return {
        "instances": instances,
        "ports": [
            {"name": name, "direction": ports[name]["direction"]}
            for name in sorted(ports)
        ],
        "connectivity_partitions": _partitions(terms_by_instance, ports, port_nets),
    }


def compare_fingerprints(source: dict[str, Any], readable_copy: dict[str, Any]) -> dict[str, Any]:
    differences = {
        key: {"source": source.get(key), "readable": readable_copy.get(key)}
        for key in sorted(set(source) | set(readable_copy))
        if source.get(key) != readable_copy.get(key)
    }
    return {"status": "equal" if not differences else "different", "differences": differences}


def resolve_spectre_term_orders(client: Any, manifest: dict[str, Any]) -> dict[str, list[str]]:
    """Resolve each instance order from its exact saved master interface."""
    from .device_reader import read_device
    from .render import connection_term_order

    interfaces: dict[tuple[str, str, str], dict[str, Any]] = {}
    result: dict[str, list[str]] = {}
    for instance in manifest["instances"]:
        key = (instance["lib"], instance["cell"], instance["view"])
        if key not in interfaces:
            interfaces[key] = read_device(client, *key)
        device = interfaces[key]
        symbol_order = [terminal["name"] for terminal in device["symbol"]["terminals"]]
        cdf_order = list(device["cdf"]["spectre"]["term_order"])
        order = connection_term_order(
            symbol_order, cdf_order, list(instance.get("spectre_term_order", []))
        )
        if not order or set(order) != set(instance["terms"]):
            raise ValueError(f"cannot resolve complete Spectre terminal order for {instance['name']}")
        result[instance["name"]] = order
    return result


def symbol_interface(readback: dict[str, Any]) -> dict[str, Any]:
    return {
        "pin_order": list(readback.get("pinOrder", [])),
        "terminals": sorted(
            ({
                "name": terminal["name"],
                "direction": terminal.get("direction", ""),
                "num_bits": int(terminal.get("numBits", 1)),
            } for terminal in readback["terms"]),
            key=lambda item: item["name"],
        ),
    }
