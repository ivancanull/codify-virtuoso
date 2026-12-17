from __future__ import annotations

import importlib.util
from pathlib import Path
from uuid import uuid4

import pytest


ROOT = Path(__file__).parents[1]


def load_scanner():
    spec = importlib.util.spec_from_file_location(
        f"scan_pdk_library_{uuid4().hex}", ROOT / "scan_pdk_library.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_select_devices_uses_explicit_family_rules() -> None:
    scanner = load_scanner()
    cells = [
        {"name": "mos_alpha", "views": ["symbol"]},
        {"name": "mos_beta", "views": ["layout", "symbol"]},
        {"name": "bipolar_alpha", "views": ["symbol"]},
        {"name": "passive_alpha", "views": ["symbol"]},
    ]

    selected = scanner.select_devices(cells, [r"^mos_"], [r"^bipolar_"])

    assert [item["name"] for item in selected["fet"]] == ["mos_alpha", "mos_beta"]
    assert [item["name"] for item in selected["bjt"]] == ["bipolar_alpha"]


def test_select_devices_allows_overlapping_rules_within_one_family() -> None:
    scanner = load_scanner()
    cells = [{"name": "mos_alpha", "views": ["symbol"]}]

    selected = scanner.select_devices(cells, [r"^mos_", r"alpha$"], [])

    assert [item["name"] for item in selected["fet"]] == ["mos_alpha"]


def test_select_devices_rejects_cross_family_overlap() -> None:
    scanner = load_scanner()
    cells = [{"name": "device_alpha", "views": ["symbol"]}]

    with pytest.raises(ValueError, match="classification overlap"):
        scanner.select_devices(cells, [r"^device"], [r"alpha$"])


def test_read_cell_inventory_rejects_a_malformed_response() -> None:
    scanner = load_scanner()

    class FakeClient:
        def execute_skill(self, *_args, **_kwargs):
            return {"status": "success", "output": '("ok" (("device_alpha" "symbol")))'}

    with pytest.raises(RuntimeError, match="malformed cell record"):
        scanner.read_cell_inventory(FakeClient(), "fixture_library")


def test_view_counts() -> None:
    scanner = load_scanner()
    counts = scanner._view_counts(
        [
            {"name": "a", "views": ["symbol"]},
            {"name": "b", "views": ["layout", "symbol"]},
        ]
    )

    assert counts == {"layout": 1, "symbol": 2}
