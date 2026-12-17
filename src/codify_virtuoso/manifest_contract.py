"""Offline contracts for structural manifest levels."""

from __future__ import annotations

from typing import Any


def validate_port_net_identity(manifest: dict[str, Any]) -> None:
    """Require each top-level Cadence pin name to equal its electrical net."""
    for name, port in manifest["ports"].items():
        if name != port["net"]:
            raise ValueError(
                f"port/pin name must equal its net name: {name!r} != {port['net']!r}"
            )


def validate_instance_net_name_disjoint(manifest: dict[str, Any]) -> None:
    """Reject Cadence schematic names that create instance/signal warnings."""
    instance_names = {str(instance.get("name", "")) for instance in manifest.get("instances", [])}
    collisions = sorted(instance_names & set(manifest["nets"]))
    if collisions:
        raise ValueError(
            "instance names must not collide with electrical net names: "
            + ", ".join(collisions)
        )


def validate_netlist_manifest(manifest: dict[str, Any]) -> None:
    """Validate topology facts before placement or any OA operation."""
    if manifest.get("schema_version") != "0.2":
        raise ValueError("netlist manifest requires schema_version 0.2")
    if manifest.get("manifest_level") != "netlist":
        raise ValueError("netlist validator requires manifest_level netlist")
    if not isinstance(manifest.get("ports"), dict) or not isinstance(manifest.get("nets"), dict):
        raise ValueError("netlist manifest requires ports and nets objects")
    if not isinstance(manifest.get("instances"), list):
        raise ValueError("netlist manifest requires an instances list")
    for instance in manifest["instances"]:
        if "placement" in instance or "orientation" in instance:
            raise ValueError("netlist instances must not contain placement or orientation")
    for port in manifest["ports"].values():
        if "placement" in port or "orientation" in port:
            raise ValueError("netlist ports must not contain placement or orientation")
    validate_port_net_identity(manifest)
    validate_instance_net_name_disjoint(manifest)
