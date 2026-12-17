"""The render netlist gate resolves a non-default view hierarchy explicitly."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from codify_virtuoso.cadence.render import _export_netlist_with_switch_view_list, validate_manifest


ORIGINAL = '"spectre cmos_sch cmos.sch schematic veriloga"'


class FakeClient:
    def __init__(self, *, fail_export: bool = False) -> None:
        self.calls: list[str] = []
        self.fail_export = fail_export
        self.schematic = SimpleNamespace(export_netlist=self._export)

    def execute_skill(self, text: str, timeout: int) -> SimpleNamespace:
        self.calls.append(text)
        output = ORIGINAL if text.startswith("envGetVal") else "t"
        return SimpleNamespace(output=output, errors=[])

    def _export(self, lib: str, cell: str, output_dir: object, *, view: str) -> dict[str, str]:
        self.calls.append(f"export {lib}/{cell}/{view}")
        if self.fail_export:
            raise RuntimeError("netlister failed")
        return {"input_file": "input.scs"}


def test_sets_the_declared_list_only_for_the_export_and_restores_it() -> None:
    client = FakeClient()
    _export_netlist_with_switch_view_list(
        client, "LIB", "TOP", "out", "schematic_alt", ["schematic_alt", "cmos.sch", "schematic"]
    )
    assert client.calls == [
        'envGetVal("spectre.envOpts" "switchViewList")',
        'envSetVal("spectre.envOpts" "switchViewList" \'string "schematic_alt cmos.sch schematic")',
        "export LIB/TOP/schematic_alt",
        f'envSetVal("spectre.envOpts" "switchViewList" \'string {ORIGINAL})',
    ]


def test_restores_the_original_list_when_the_export_fails() -> None:
    client = FakeClient(fail_export=True)
    with pytest.raises(RuntimeError, match="netlister failed"):
        _export_netlist_with_switch_view_list(client, "LIB", "TOP", "out", "schematic_alt", ["schematic"])
    assert client.calls[-1] == f'envSetVal("spectre.envOpts" "switchViewList" \'string {ORIGINAL})'


def test_an_undeclared_list_leaves_the_environment_untouched() -> None:
    client = FakeClient()
    _export_netlist_with_switch_view_list(client, "LIB", "TOP", "out", "schematic", None)
    assert client.calls == ["export LIB/TOP/schematic"]


def test_rejects_an_unsafe_switch_view_name_before_any_cadence_call() -> None:
    client = FakeClient()
    with pytest.raises(ValueError, match="switch view names"):
        _export_netlist_with_switch_view_list(client, "LIB", "TOP", "out", "schematic", ['schematic")'])
    assert client.calls == []


def test_manifest_validation_rejects_a_repeated_switch_view() -> None:
    manifest = {
        "schema_version": "0.2", "manifest_level": "schematic", "view": "schematic",
        "switch_view_list": ["schematic", "schematic"],
    }
    with pytest.raises(ValueError, match="must not repeat"):
        validate_manifest(manifest)
