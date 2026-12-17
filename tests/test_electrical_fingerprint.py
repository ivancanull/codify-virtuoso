from __future__ import annotations

import pytest

from codify_virtuoso.cadence.electrical_fingerprint import (
    compare_fingerprints,
    netlist_fingerprint,
    oa_fingerprint,
    parse_spectre_instance_bodies,
)


def _saved(*, internal: str = "net15", master: str = "res", parameter: str = "1k") -> dict:
    return {
        "readback": {
            "pins": {"IN": {"direction": "input", "numBits": 1}},
            "instances": [
                {"name": "A", "lib": "analogLib", "cell": master, "view": "symbol", "params": {"r": parameter}, "terms": {"PLUS": "IN", "MINUS": internal}},
                {"name": "B", "lib": "analogLib", "cell": "cap", "view": "symbol", "params": {"c": "1p"}, "terms": {"PLUS": internal, "MINUS": "0"}},
            ],
        },
        "port_nets": {"IN": "IN"},
    }


def _orders() -> dict[str, list[str]]:
    return {"A": ["PLUS", "MINUS"], "B": ["PLUS", "MINUS"]}


def test_internal_net_rename_has_the_same_oa_fingerprint() -> None:
    source = oa_fingerprint(_saved(), _orders())
    readable = oa_fingerprint(_saved(internal="EMITTER_LINK", parameter="1K"), _orders())

    assert compare_fingerprints(source, readable) == {"status": "equal", "differences": {}}


@pytest.mark.parametrize(
    "changed, key",
    [
        (_saved(master="ind"), "instances"),
        (_saved(parameter="2k"), "instances"),
    ],
)
def test_changed_master_or_parameter_fails_oa_fingerprint(changed: dict, key: str) -> None:
    result = compare_fingerprints(oa_fingerprint(_saved(), _orders()), oa_fingerprint(changed, _orders()))

    assert result["status"] == "different"
    assert key in result["differences"]


def test_merged_or_split_endpoint_partitions_fail() -> None:
    changed = _saved(internal="IN")

    result = compare_fingerprints(oa_fingerprint(_saved(), _orders()), oa_fingerprint(changed, _orders()))

    assert "connectivity_partitions" in result["differences"]


def test_changed_port_fails() -> None:
    changed = _saved()
    changed["readback"]["pins"]["IN"]["direction"] = "output"

    result = compare_fingerprints(oa_fingerprint(_saved(), _orders()), oa_fingerprint(changed, _orders()))

    assert "ports" in result["differences"]


def test_manifest_parameter_projection_ignores_materialized_cdf_defaults() -> None:
    source = _saved()
    readable = _saved(parameter="1K")
    readable["readback"]["instances"][0]["params"]["callbackDefault"] = "unused"
    manifest = {
        "instances": [
            {"name": "A", "params": {"r": "1k"}},
            {"name": "B", "params": {"c": "1p"}},
        ]
    }

    result = compare_fingerprints(
        oa_fingerprint(source, _orders(), manifest),
        oa_fingerprint(readable, _orders(), manifest),
    )

    assert result == {"status": "equal", "differences": {}}


def test_exported_netlist_fingerprint_ignores_internal_node_spelling() -> None:
    manifest = {
        "ports": {"IN": {"net": "IN", "direction": "input"}},
        "instances": [
            {"name": "A", "terms": {"PLUS": "IN", "MINUS": "n1"}},
            {"name": "B", "terms": {"PLUS": "n1", "MINUS": "0"}},
        ],
    }
    source_text = "A (IN n1) resistor r=1k\nB (n1 0) capacitor c=1p\n"
    copy_text = "A (IN EMITTER_LINK) resistor r=1K\nB (EMITTER_LINK 0) capacitor c=1p\n"
    source_bodies = parse_spectre_instance_bodies(source_text)
    copy_bodies = parse_spectre_instance_bodies(copy_text)
    source_nodes = {name: records[-1]["nodes"] for name, records in source_bodies.items()}
    copy_nodes = {name: records[-1]["nodes"] for name, records in copy_bodies.items()}

    source = netlist_fingerprint(manifest, source_nodes, _orders(), source_bodies)
    readable = netlist_fingerprint(manifest, copy_nodes, _orders(), copy_bodies)

    assert compare_fingerprints(source, readable)["status"] == "equal"


def test_spectre_instance_body_is_independent_of_line_wrapping() -> None:
    one_line = "Q0 (c b e s) qmodel area=2 ns=2 m=Mul mult=(Mul)\n"
    wrapped = (
        "Q0 (c b e s) qmodel area=2 \\\n"
        "        ns=2 m=Mul \\\n"
        "        mult=(Mul)\n"
    )

    assert parse_spectre_instance_bodies(one_line) == parse_spectre_instance_bodies(wrapped)
