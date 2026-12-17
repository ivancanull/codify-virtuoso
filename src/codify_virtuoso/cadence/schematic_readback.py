"""Turn a saved OA schematic readback into one immutable semantic artifact."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any, Mapping

from codify_virtuoso.cadence.render import expand_numeric_bundle
from codify_virtuoso.manifest_contract import validate_netlist_manifest


READBACK_SCHEMA_VERSION = "0.1"
READBACK_KIND = "schematic_saved_oa_readback_manifest"
NETLIST_READBACK_KIND = "schematic_netlist_readback_manifest"


class SchematicReadbackError(RuntimeError):
    """The saved schematic cannot be represented as a trusted readback artifact."""


class SchematicReadbackDriftError(SchematicReadbackError):
    """The current saved OA schematic differs from a supplied readback artifact."""


def build_netlist_readback_manifest(saved: Mapping[str, Any]) -> dict[str, Any]:
    """Project a saved schematic into a compact connectivity-oriented record."""
    snapshot = _semantic_saved_schematic(saved)
    instances = []
    concrete_instances = []
    for raw in snapshot["instances"]:
        value = _mapping(raw, "saved schematic instance")
        name = _non_empty_string(value.get("name"), "instance.name")
        names = expand_numeric_bundle(name, allow_repetition=False)
        terms = {key: value["terms"][key] for key in sorted(_mapping(value.get("terms"), "instance.terms"))}
        expanded_terms = {terminal: expand_numeric_bundle(net) for terminal, net in terms.items()}
        widths = {terminal: len(nets) for terminal, nets in expanded_terms.items() if len(nets) != len(names)}
        if widths:
            raise SchematicReadbackError(
                "instance {!r} bundle width {} differs from terminal widths {}".format(name, len(names), widths)
            )
        num_inst = value.get("numInst", 1)
        if not isinstance(num_inst, int) or num_inst != len(names):
            raise SchematicReadbackError(
                "instance {!r} reports numInst {!r}, expected {}".format(name, num_inst, len(names))
            )
        instance = {
            "name": name,
            "num_instances": num_inst,
            "library": _non_empty_string(value.get("lib"), "instance.lib"),
            "cell": _non_empty_string(value.get("cell"), "instance.cell"),
            "view": _non_empty_string(value.get("view"), "instance.view"),
            "terms": terms,
            "parameters": _json_value(_mapping(value.get("params"), "instance.params"), "instance.params"),
        }
        instances.append(instance)
        for index, concrete_name in enumerate(names):
            concrete_instances.append(
                {
                    "name": concrete_name,
                    "source_instance": name,
                    "library": instance["library"],
                    "cell": instance["cell"],
                    "view": instance["view"],
                    "terms": {terminal: nets[index] for terminal, nets in expanded_terms.items()},
                    "parameters": instance["parameters"],
                }
            )
    ports = {
        name: {"direction": _mapping(snapshot["pins"][name], "pin").get("direction"), "net": snapshot["port_nets"][name]}
        for name in sorted(snapshot["pins"])
    }
    for name, port in ports.items():
        _non_empty_string(port["direction"], "port {} direction".format(name))
        _non_empty_string(port["net"], "port {} net".format(name))
    nets = {
        name: sorted(_mapping(snapshot["nets"][name], "net").get("connections", []))
        for name in sorted(snapshot["nets"])
    }
    return {
        "schema_version": "0.1",
        "kind": NETLIST_READBACK_KIND,
        "status": "complete",
        "target": snapshot["target"],
        "ports": ports,
        "instances": sorted(instances, key=lambda item: item["name"]),
        "concrete_instances": sorted(concrete_instances, key=lambda item: item["name"]),
        "nets": nets,
    }


def canonical_json_sha256(value: object) -> str:
    """Fingerprint semantic data independently of JSON whitespace and key order."""
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    return hashlib.sha256(encoded).hexdigest()


def _json_value(value: Any, context: str) -> Any:
    """Copy only deterministic JSON data from the Bridge reader result."""
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise SchematicReadbackError("{} contains a non-finite float".format(context))
        return value
    if isinstance(value, Mapping):
        if not all(isinstance(key, str) for key in value):
            raise SchematicReadbackError("{} contains a non-string object key".format(context))
        return {
            key: _json_value(value[key], "{}.{}".format(context, key))
            for key in sorted(value)
        }
    if isinstance(value, (list, tuple)):
        return [_json_value(item, "{}[]".format(context)) for item in value]
    raise SchematicReadbackError("{} is not JSON data: {!r}".format(context, value))


def _mapping(value: Any, context: str) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise SchematicReadbackError("{} must be an object".format(context))
    if not all(isinstance(key, str) for key in value):
        raise SchematicReadbackError("{} must use string object keys".format(context))
    return {key: value[key] for key in value}


def _non_empty_string(value: Any, context: str) -> str:
    if not isinstance(value, str) or not value:
        raise SchematicReadbackError("{} must be a non-empty string".format(context))
    return value


def _sorted_records(records: list[Any]) -> list[Any]:
    """Sort OA collections that do not have a semantic order."""
    return sorted(records, key=lambda value: json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True))


def _normalized_snapshot(snapshot: Mapping[str, Any]) -> dict[str, Any]:
    """Normalize a semantic snapshot whose collection order is not a design fact."""
    target = _mapping(snapshot.get("target"), "saved schematic target")
    target = {
        "library": _non_empty_string(target.get("library"), "saved schematic target.library"),
        "cell": _non_empty_string(target.get("cell"), "saved schematic target.cell"),
        "view": _non_empty_string(target.get("view"), "saved schematic target.view"),
    }
    # Any schematic-type view is readable; the view name is part of the identity.

    instances = snapshot.get("instances")
    if not isinstance(instances, list):
        raise SchematicReadbackError("saved schematic instances must be a list")
    nets = _mapping(snapshot.get("nets"), "saved schematic nets")
    pins = _mapping(snapshot.get("pins"), "saved schematic pins")
    notes = snapshot.get("notes")
    if not isinstance(notes, list):
        raise SchematicReadbackError("saved schematic notes must be a list")
    port_nets = _mapping(snapshot.get("port_nets"), "saved schematic port_nets")

    normalized_instances = [_json_value(instance, "saved schematic instance") for instance in instances]
    normalized_nets = _json_value(nets, "saved schematic nets")
    normalized_pins = _json_value(pins, "saved schematic pins")
    normalized_notes = [_json_value(note, "saved schematic note") for note in notes]
    normalized_port_nets = _json_value(port_nets, "saved schematic port nets")

    return {
        "target": target,
        "instances": _sorted_records(normalized_instances),
        "nets": normalized_nets,
        "pins": normalized_pins,
        "notes": _sorted_records(normalized_notes),
        "port_nets": normalized_port_nets,
    }


def _semantic_saved_schematic(saved: Mapping[str, Any]) -> dict[str, Any]:
    """Normalize the fields emitted by ``read_saved_schematic``."""
    readback = _mapping(saved.get("readback"), "saved schematic readback")
    return _normalized_snapshot(
        {
            "target": saved.get("target"),
            "instances": readback.get("instances"),
            "nets": readback.get("nets"),
            "pins": readback.get("pins"),
            "notes": readback.get("notes"),
            "port_nets": saved.get("port_nets"),
        }
    )


def saved_schematic_sha256(saved: Mapping[str, Any]) -> str:
    """Fingerprint the current saved OA semantic state used by later consumers."""
    return canonical_json_sha256(_semantic_saved_schematic(saved))


def _contract_error(error: Exception) -> str:
    return "{}: {}".format(type(error).__name__, error)


def _readback_instance(instance: Any, index: int) -> dict[str, Any]:
    value = _mapping(instance, "saved schematic instance {}".format(index))
    required = {
        field: _non_empty_string(value.get(field), "saved schematic instance {}.{}".format(index, field))
        for field in ("name", "lib", "cell", "view")
    }
    terms = _mapping(value.get("terms"), "saved schematic instance {}.terms".format(index))
    params = _mapping(value.get("params"), "saved schematic instance {}.params".format(index))
    if not all(isinstance(key, str) and isinstance(net, str) and net for key, net in terms.items()):
        raise SchematicReadbackError("saved schematic instance {} has unreadable terminal bindings".format(index))
    return {
        **required,
        "terms": {name: terms[name] for name in sorted(terms)},
        "params": _json_value(params, "saved schematic instance {}.params".format(index)),
    }


def _netlist_manifest(snapshot: Mapping[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
    """Derive only the concrete topology facts the saved OA exposes."""
    reasons: list[str] = []
    target = _mapping(snapshot.get("target"), "saved schematic target")
    try:
        nets = _mapping(snapshot.get("nets"), "saved schematic nets")
        pins = _mapping(snapshot.get("pins"), "saved schematic pins")
        port_nets = _mapping(snapshot.get("port_nets"), "saved schematic port nets")
        instances = snapshot.get("instances")
        if not isinstance(instances, list):
            raise SchematicReadbackError("saved schematic instances must be a list")
    except SchematicReadbackError as error:
        return None, [_contract_error(error)]

    manifest_instances: list[dict[str, Any]] = []
    for index, instance in enumerate(instances):
        try:
            raw_instance = _mapping(instance, "saved schematic instance {}".format(index))
            if raw_instance.get("nlAction"):
                reasons.append(
                    "instance {!r} has nlAction {!r}, which the manifest renderer cannot represent".format(
                        raw_instance.get("name"), raw_instance["nlAction"]
                    )
                )
            manifest_instances.append(_readback_instance(raw_instance, index))
        except SchematicReadbackError as error:
            reasons.append(_contract_error(error))

    ports: dict[str, dict[str, Any]] = {}
    for name in sorted(pins):
        pin = pins[name]
        if not isinstance(pin, Mapping):
            reasons.append("pin {!r} is not an object".format(name))
            continue
        net = port_nets.get(name)
        if not isinstance(net, str) or not net:
            reasons.append("pin {!r} has no readable saved OA net binding".format(name))
            continue
        if name != net:
            reasons.append(
                "pin {!r} binds net {!r}; this project requires port and net names to match".format(name, net)
            )
            continue
        direction = pin.get("direction")
        if not isinstance(direction, str) or not direction:
            reasons.append("pin {!r} has no readable direction".format(name))
            continue
        ports[name] = {"net": net, "direction": direction}

    if reasons:
        return None, sorted(set(reasons))

    manifest: dict[str, Any] = {
        "schema_version": "0.2",
        "manifest_level": "netlist",
        "library": target["library"],
        "cell": target["cell"],
        "view": target["view"],
        # The reader sees concrete stored values, not the source variable bindings.
        "variables": [],
        "nets": {name: {} for name in sorted(nets)},
        "ports": ports,
        "instances": sorted(manifest_instances, key=lambda instance: instance["name"]),
    }
    try:
        validate_netlist_manifest(manifest)
    except Exception as error:
        return None, [_contract_error(error)]
    return manifest, []


def _schematic_manifest(
    snapshot: Mapping[str, Any], netlist_manifest: Mapping[str, Any] | None
) -> tuple[dict[str, Any] | None, list[str]]:
    """Add placement only when every field is explicit in the OA readback."""
    if netlist_manifest is None:
        return None, ["netlist readback contract is unsupported"]
    reasons: list[str] = []
    manifest = json.loads(json.dumps(netlist_manifest))
    manifest["manifest_level"] = "schematic"
    instances = snapshot["instances"]
    by_name = {instance["name"]: instance for instance in instances}
    for instance in manifest["instances"]:
        raw_instance = by_name[instance["name"]]
        xy, orient = raw_instance.get("xy"), raw_instance.get("orient")
        if not _is_point(xy) or not isinstance(orient, str) or not orient:
            reasons.append("instance {!r} has no readable saved placement".format(instance["name"]))
            continue
        instance["placement"] = {"xy": xy, "orientation": orient}

    pins = _mapping(snapshot["pins"], "saved schematic pins")
    for name, port in manifest["ports"].items():
        pin = pins[name]
        if isinstance(pin, Mapping):
            xy, orient = pin.get("xy"), pin.get("orient")
        else:
            xy, orient = None, None
        if not _is_point(xy) or not isinstance(orient, str) or not orient:
            reasons.append(
                "pin {!r} has no saved placement; the current Bridge reader exposes no top-level pin coordinates"
                .format(name)
            )
            continue
        port["placement"] = {"xy": xy, "orientation": orient}

    if reasons:
        return None, sorted(set(reasons))
    try:
        # Import lazily to avoid coupling the pure netlist readback path to OA render code.
        from codify_virtuoso.cadence.render import validate_manifest

        validate_manifest(manifest)
    except Exception as error:
        return None, [_contract_error(error)]
    return manifest, []


def _is_point(value: Any) -> bool:
    return (
        isinstance(value, list)
        and len(value) == 2
        and all(isinstance(coordinate, (int, float)) and math.isfinite(float(coordinate)) for coordinate in value)
    )


def _contract(manifest: dict[str, Any] | None, reasons: list[str]) -> dict[str, Any]:
    if manifest is None:
        return {"status": "unsupported", "reasons": reasons}
    return {
        "status": "supported",
        "manifest": manifest,
        "manifest_sha256": canonical_json_sha256(manifest),
    }


def build_readback_manifest(
    saved: Mapping[str, Any], *, bridge: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    """Create the single OA-authoritative artifact later operations may trust."""
    snapshot = _semantic_saved_schematic(saved)
    netlist_manifest, netlist_reasons = _netlist_manifest(snapshot)
    schematic_manifest, schematic_reasons = _schematic_manifest(snapshot, netlist_manifest)
    raw_readback = {
        "readback": _json_value(saved["readback"], "saved schematic raw readback"),
        "port_nets": _json_value(saved["port_nets"], "saved schematic raw port nets"),
    }
    manifest: dict[str, Any] = {
        "schema_version": READBACK_SCHEMA_VERSION,
        "kind": READBACK_KIND,
        "status": "complete",
        "target": snapshot["target"],
        "saved_schematic": snapshot,
        "saved_schematic_sha256": canonical_json_sha256(snapshot),
        "contracts": {
            "netlist": _contract(netlist_manifest, netlist_reasons),
            "schematic": _contract(schematic_manifest, schematic_reasons),
        },
        "unknown": [
            "Original creation-manifest variable bindings are not recoverable from the saved OA schematic.",
            "The current Bridge reader reports CDF values it can expose; it does not prove omitted values are absent.",
        ],
        "provenance": {
            "authority": "saved OA schematic read through an explicit verified session",
            "creation_manifest": "historical only; never use it as later execution authority after OA edits",
        },
        "raw_readback": raw_readback,
    }
    if bridge is not None:
        manifest["bridge"] = _json_value(bridge, "Bridge evidence")
    return manifest


def validate_readback_manifest(manifest: Mapping[str, Any]) -> None:
    """Reject altered, incomplete, or internally inconsistent readback artifacts."""
    if manifest.get("schema_version") != READBACK_SCHEMA_VERSION or manifest.get("kind") != READBACK_KIND:
        raise SchematicReadbackError("unsupported schematic readback manifest identity")
    if manifest.get("status") != "complete":
        raise SchematicReadbackError("schematic readback manifest is not complete")
    snapshot = manifest.get("saved_schematic")
    if not isinstance(snapshot, Mapping):
        raise SchematicReadbackError("schematic readback manifest lacks saved_schematic")
    expected = manifest.get("saved_schematic_sha256")
    actual = canonical_json_sha256(_normalized_snapshot(snapshot))
    if not isinstance(expected, str) or expected != actual:
        raise SchematicReadbackError("schematic readback manifest saved_schematic_sha256 does not match its saved state")
    if manifest.get("target") != snapshot.get("target"):
        raise SchematicReadbackError("schematic readback target does not match its saved state")

    contracts = manifest.get("contracts")
    if not isinstance(contracts, Mapping):
        raise SchematicReadbackError("schematic readback manifest lacks contracts")
    for level in ("netlist", "schematic"):
        contract = contracts.get(level)
        if not isinstance(contract, Mapping) or contract.get("status") not in {"supported", "unsupported"}:
            raise SchematicReadbackError("schematic readback {} contract is invalid".format(level))
        if contract["status"] == "supported":
            contract_manifest = contract.get("manifest")
            expected_contract_hash = contract.get("manifest_sha256")
            if not isinstance(contract_manifest, dict):
                raise SchematicReadbackError("supported {} contract lacks a manifest".format(level))
            if expected_contract_hash != canonical_json_sha256(contract_manifest):
                raise SchematicReadbackError("{} contract manifest hash does not match".format(level))
            if level == "netlist":
                validate_netlist_manifest(contract_manifest)
            else:
                from codify_virtuoso.cadence.render import validate_manifest

                validate_manifest(contract_manifest)
        elif not isinstance(contract.get("reasons"), list) or not all(
            isinstance(reason, str) and reason for reason in contract["reasons"]
        ):
            raise SchematicReadbackError("unsupported {} contract lacks reasons".format(level))


def load_readback_manifest(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise SchematicReadbackError("cannot read schematic readback manifest {}: {}".format(path, error)) from error
    except json.JSONDecodeError as error:
        raise SchematicReadbackError("invalid schematic readback manifest {}: {}".format(path, error)) from error
    if not isinstance(value, dict):
        raise SchematicReadbackError("schematic readback manifest must be a JSON object")
    validate_readback_manifest(value)
    return value


def assert_saved_schematic_matches_readback(manifest: Mapping[str, Any], saved: Mapping[str, Any]) -> None:
    """Fail closed when a hand edit changed the saved OA schematic."""
    validate_readback_manifest(manifest)
    expected = str(manifest["saved_schematic_sha256"])
    actual = saved_schematic_sha256(saved)
    if actual != expected:
        raise SchematicReadbackDriftError(
            "saved OA schematic differs from readback manifest: expected {}, observed {}".format(expected, actual)
        )


def contract_manifest_from_readback(manifest: Mapping[str, Any], *, level: str) -> dict[str, Any]:
    """Return one supported readback contract without falling back to source manifests."""
    validate_readback_manifest(manifest)
    if level not in {"netlist", "schematic"}:
        raise SchematicReadbackError("unknown readback contract level: {}".format(level))
    contract = manifest["contracts"][level]
    if contract["status"] != "supported":
        raise SchematicReadbackError(
            "saved OA schematic is not {}-contract compatible: {}".format(level, contract.get("reasons", []))
        )
    return contract["manifest"]
