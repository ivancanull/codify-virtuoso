"""Keep the parser-spec skill synchronized with the strict v0.1 contracts."""

from __future__ import annotations

import json
from pathlib import Path

from _private_patterns import GENERIC, private_patterns
import re


ROOT = Path(__file__).parents[1]
SKILL = ROOT / ".agents/skills/simulation/spectre-psf-parser-spec-workflow"
REFERENCES = SKILL / "references"


def _json_example(name: str) -> dict[str, object]:
    content = (REFERENCES / name).read_text(encoding="utf-8")
    match = re.search(r"```json\n(.*?)\n```", content, re.DOTALL)
    assert match is not None, name
    value = json.loads(match.group(1))
    assert isinstance(value, dict)
    return value


def test_skill_is_routed_and_uses_safe_placeholders() -> None:
    name = "spectre-psf-parser-spec-workflow"
    paths = (
        ROOT / "README.md",
        ROOT / ".agents/skills/core/codify-virtuoso/SKILL.md",
        ROOT / ".agents/skills/simulation/standalone-spectre-manifest-workflow/SKILL.md",
        *SKILL.rglob("*.md"),
    )
    content = "\n".join(path.read_text(encoding="utf-8") for path in paths)
    assert all(name in path.read_text(encoding="utf-8") for path in paths[:3])
    assert "/home/" not in content
    assert not any(p.lower() in content.lower() for p in private_patterns())


def test_documented_parser_specs_have_exact_v01_fields() -> None:
    dc = _json_example("dc-parser-spec.md")
    assert set(dc) == {"schema_version", "kind", "signals"}
    assert set(dc["signals"][0]) == {"name", "result_file", "raw_key", "unit", "multiplier"}

    ac = _json_example("ac-transfer-parser-spec.md")
    assert set(ac) == {
        "schema_version", "kind", "result_file", "frequency_key", "input",
        "output", "signal_unit", "transfer_name",
    }
    assert set(ac["input"]) == {"name", "raw_key"}
    assert set(ac["output"]) == {"name", "raw_key"}

    sp = _json_example("sp-parser-spec.md")
    assert set(sp) == {
        "schema_version", "kind", "test_name", "result_file", "frequency_key",
        "s_parameters", "ports",
    }
    assert set(sp["s_parameters"]) == {"S11", "S21", "S12", "S22"}
    assert all(set(entry) == {"raw_key", "unit"} for entry in sp["s_parameters"].values())
    assert all(set(port) == {"name", "reference_impedance_ohm"} for port in sp["ports"])

    hb = _json_example("hb-parser-spec.md")
    assert set(hb) == {
        "schema_version", "kind", "test_name", "parent_result_file", "sweep",
        "point_result_file_pattern", "frequency_key", "signals",
    }
    assert set(hb["sweep"]) == {"name", "raw_key", "unit"}
    assert set(hb["signals"][0]) == {"name", "raw_key", "unit", "multiplier"}


def test_skill_names_every_cli_product_and_metric_boundary() -> None:
    content = "\n".join(path.read_text(encoding="utf-8") for path in SKILL.rglob("*.md"))
    for command in (
        "parse_dc_psf.py",
        "parse_ac_transfer_psf.py",
        "parse_sp_psf.py",
        "parse_hb_psf.py",
    ):
        assert command in content
    for product in (
        "dc_operating_points.json",
        "ac_transfer.csv",
        "sparameters.csv",
        "hb_spectrum.csv",
    ):
        assert product in content
    assert "metric-neutral" in content
    assert "does not calculate THD, Vpp, gain, power, compression" in content
    assert "current DC and AC-transfer parsers" in content
