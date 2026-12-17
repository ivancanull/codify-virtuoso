"""Generic deck-run readout over synthetic PSF-ASCII files and sweep-point folders."""

from __future__ import annotations

from pathlib import Path

import pytest

from codify_virtuoso.cadence import deck_readout


DC_OP = """HEADER
"PSFversion" "1.00"
"analysis type" "dc"
"analysis name" "dcOp"
TYPE
"V" FLOAT DOUBLE PROP(
"units" "V"
)
"I" FLOAT DOUBLE PROP(
"units" "A"
)
VALUE
"VDD" "V" 1.000000000000000e+00
"VSRC:p" "I" -1.0e-03
"net12" "V" 1.250000000000000e+00
"label" "V" "text"
END
"""

DC_OP_INFO = """HEADER
"PSFversion" "1.00"
"analysis type" "info"
TYPE
"bjt" STRUCT(
"temp" FLOAT DOUBLE PROP(
"units" "C"
)
"ic" FLOAT DOUBLE PROP(
"units" "A"
)
"vce" FLOAT DOUBLE PROP(
"units" "V"
)
) PROP(
"key" "inst"
)
VALUE
"DUT.X1.Q4.q" "bjt" (
27.5654
9.762000000000000e-03
0.448
) PROP(
"model" "DUT.X1.Q4.qmod"
)
"DUT.X1.Q0.q" "bjt" (
27.1
6.497000000000000e-04
0.744
) PROP(
"model" "DUT.X1.Q0.qmod"
)
END
"""


@pytest.fixture
def psf(tmp_path: Path) -> Path:
    root = tmp_path / "raw" / "psf"
    root.mkdir(parents=True)
    (root / "dcOp.dc").write_text(DC_OP, encoding="utf-8")
    (root / "dcOpInfo.info").write_text(DC_OP_INFO, encoding="utf-8")
    return root


def test_dc_scalars_keeps_finite_numbers_by_raw_key(psf: Path) -> None:
    values = deck_readout.dc_scalars(psf)
    assert values["VDD"] == 1.0
    assert values["VSRC:p"] == pytest.approx(-1.0e-03)
    assert values["net12"] == 1.25
    assert "label" not in values


def test_operating_points_read_named_struct_fields_and_refuse_missing(psf: Path) -> None:
    q4 = "DUT.X1.Q4.q"
    points = deck_readout.operating_points(psf, [q4], ["ic", "vce"])
    assert points == {q4: {"ic": pytest.approx(9.762e-3), "vce": 0.448}}
    with pytest.raises(ValueError, match="lacks beta"):
        deck_readout.operating_points(psf, [q4], ["beta"])
    with pytest.raises(ValueError, match="lacks ic"):
        deck_readout.operating_points(psf, ["DUT.NOPE.q"], ["ic"])


def test_sweep_points_report_contiguity_and_prefix_links_follow_it(tmp_path: Path) -> None:
    psf = tmp_path / "hb" / "psf"
    psf.mkdir(parents=True)
    for index in (0, 1, 2, 4):
        (psf / "sweephb-{:03d}_hb.fd.pss_hb".format(index)).write_text("PSF", encoding="utf-8")
        (psf / "sweephb-{:03d}_hb.fi.pss_hb".format(index)).write_text("PSF", encoding="utf-8")   # sibling family, ignored
    (psf / "logFile").write_text("", encoding="utf-8")
    inventory = deck_readout.sweep_points(psf)
    assert inventory["count"] == 4 and inventory["contiguous_from_zero"] == 3 and inventory["missing_below_max"] == [3]
    assert all(path.endswith("_hb.fd.pss_hb") for path in inventory["files"].values())
    with pytest.raises(ValueError, match="more than one file for sweep point 0"):
        deck_readout.sweep_points(psf, pattern=r"^sweephb-(\d+)_.*\.pss_hb$")

    prefix = deck_readout.prefix_links(psf, 2, tmp_path / "prefix")
    assert sorted(p.name for p in prefix.iterdir()) == ["sweephb-000_hb.fd.pss_hb", "sweephb-001_hb.fd.pss_hb"]
    assert all(p.is_symlink() for p in prefix.iterdir())
    with pytest.raises(ValueError, match="not contiguous"):
        deck_readout.prefix_links(psf, 4, tmp_path / "prefix2")


def test_run_summary_reads_only_manifests(tmp_path: Path) -> None:
    from codify_virtuoso.cadence.deck_runner import write_json, KIND, CASE_KIND
    root = tmp_path / "run"
    write_json(root / "manifest.json", {"kind": KIND, "status": "completed", "cases": {"c1": {}}})
    write_json(root / "c1" / "manifest.json", {"kind": CASE_KIND, "status": "completed",
                                               "tests": {"dc_op": {"status": "completed", "raw_psf": "/x/psf"}}})
    summary = deck_readout.run_summary(root)
    assert summary["cases"] == {"c1": {"status": "completed", "tests": {"dc_op": "completed"}, "raw_psf": {"dc_op": "/x/psf"}}}
    write_json(root / "manifest.json", {"kind": "other"})
    with pytest.raises(ValueError, match="not a deck-experiment run"):
        deck_readout.run_summary(root)
