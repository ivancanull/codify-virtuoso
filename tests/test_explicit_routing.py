from __future__ import annotations

import pytest

from codify_virtuoso.cadence.explicit_routing import (
    compare_explicit_geometry,
    explicit_routing_commands,
    validate_explicit_routing,
)
from codify_virtuoso.cadence.schematic_routing import routing_mode

ROUTING = {
    "mode": "explicit",
    "wires": [{"points": [[0, 0], [0, -0.5], [1, -0.5]]}, {"points": [[1, -0.5], [1, -1]]}],
    "labels": [{"net": "mid", "xy": [0.5, -0.5], "wire": 0, "segment": 1}],
}


def test_explicit_mode_is_accepted_and_validated() -> None:
    assert routing_mode({"routing": ROUTING}) == "explicit"
    with pytest.raises(ValueError, match="orthogonal"):
        validate_explicit_routing({"mode": "explicit", "wires": [{"points": [[0, 0], [1, 1]]}]})
    with pytest.raises(ValueError, match="grid"):
        validate_explicit_routing({"mode": "explicit", "wires": [{"points": [[0, 0], [0.03, 0]]}]})
    with pytest.raises(ValueError, match="segment"):
        validate_explicit_routing({**ROUTING, "labels": [{"net": "x", "xy": [0, 0], "wire": 0, "segment": 5}]})


def test_one_command_per_segment_with_its_label() -> None:
    commands = explicit_routing_commands(ROUTING)
    assert len(commands) == 3
    assert 'schCreateWire(cv "draw" "full"' in commands[0]
    assert "schCreateWireLabel" in commands[1] and '"mid"' in commands[1] and '"R0"' in commands[1]
    assert "schCreateWireLabel" not in commands[0] + commands[2]


def test_geometry_comparison_ignores_how_segments_are_split() -> None:
    saved = {"wires": [{"points": [[0, 0], [0, -0.5]]}, {"points": [[0, -0.5], [0.5, -0.5]]},
                       {"points": [[0.5, -0.5], [1, -0.5], [1, -1]]}],
             "labels": [{"net": "mid", "text": "mid"}]}
    assert compare_explicit_geometry(ROUTING, saved)["status"] == "passed"
    saved["wires"].pop()
    with pytest.raises(ValueError, match="differ"):
        compare_explicit_geometry(ROUTING, saved)
