"""Offline tests for the Calibre DRC/LVS report parsers, on synthetic report text."""

from __future__ import annotations

from codify_virtuoso.cadence.calibre_report import (
    drc_verdict,
    extraction_messages,
    lvs_verdict,
    parse_drc_summary,
    parse_lvs_report,
)

DASH = "-" * 82

DRC_WITH_RESULTS = f"""\
{DASH}
--- RUNTIME WARNINGS
---
{DASH}
--- ORIGINAL LAYER STATISTICS
---
LAYER M1 ................ TOTAL Original Geometry Count = 3 (3)
LAYER M2 ................ TOTAL Original Geometry Count = 0 (0)
{DASH}
--- RULECHECK RESULTS STATISTICS
---
RULECHECK RULE.A.1 ................ TOTAL Result Count = 0  (0)
RULECHECK RULE.W.2_M2 ............. TOTAL Result Count = 2  (5)
RULECHECK RULE.EN.3.R ............. TOTAL Result Count = 1  (1)
{DASH}
--- RULECHECK RESULTS STATISTICS (BY CELL)
---
CELL TOP .................. TOTAL Result Count = 3 (6)
    RULECHECK RULE.W.2_M2 ... TOTAL Result Count = 2  (5)
    RULECHECK RULE.EN.3.R ... TOTAL Result Count = 1  (1)
{DASH}
--- SUMMARY
---
TOTAL CPU Time:                  0
TOTAL DRC RuleChecks Executed:   3
TOTAL DRC Results Generated:     3 (6)
"""

DRC_CLEAN = """\
--- RULECHECK RESULTS STATISTICS
---
RULECHECK RULE.A.1 ................ TOTAL Result Count = 0  (0)
--- SUMMARY
---
TOTAL DRC RuleChecks Executed:   1
TOTAL DRC Results Generated:     0 (0)
"""

STARS = "*" * 110


def lvs_banner(result: str) -> str:
    return f"""\
                               OVERALL COMPARISON RESULTS

                         #       ###################
                         #       #   {result:^13} #
                         #       ###################

{STARS}
                                      CELL  SUMMARY
{STARS}

  Result         Layout                        Source
  -----------    -----------                   --------------
  {result:<14} INV                           INV
"""


LVS_CORRECT = lvs_banner("CORRECT") + f"""
{STARS}
                               INFORMATION AND WARNINGS
{STARS}
                  Matched    Matched    Unmatched    Unmatched    Component
   Ports:               4          4            0            0
   Nets:                4          4            0            0
   Instances:           2          2            0            0    nfet
"""

LVS_INCORRECT = lvs_banner("INCORRECT") + f"""
  Error:    Connectivity errors.
  Error:    Property errors.

{STARS}
                               INFORMATION AND WARNINGS
{STARS}
 Nets:               5         4    *
   Instances:           1          1            1            0    nfet

{STARS}
                                 INCORRECT OBJECTS
{STARS}
LEGEND:
  ne  = Naming Error (same layout name found in source

{STARS}
                                   INCORRECT NETS
DISC#  LAYOUT NAME                                               SOURCE NAME
{STARS}

  1    Net OUT                                                   OUT
       --- 2 Connections On This Net ---                         --- 2 Connections On This Net ---
       --------------------------                                --------------------------
       X0(0.1000,0.2000):D                                       ** missing connection **

--------------------------------------------------------------------------------------------------------------

{STARS}
                                      PROPERTY ERRORS
DISC#  LAYOUT                                                    SOURCE                      ERROR
{STARS}

  2    X1(0.5000,0.2000)  pfet                                   M1  pfet
       w: 1e-06                                                  w: 2e-06                    -1e-06

{STARS}
                                DETAILED ERROR ANALYSIS
       LAYOUT NAME                                               SOURCE NAME
{STARS}

          (This section contains detailed error analysis and suggestions for
           fixing the layout errors).

--------------------------------------------------------------------------------------------------------------
                                     Pin swap error
 Swapped pins S and D of LAYOUT instance X0(0.1000,0.2000)[nfet]

  Error:    Connectivity errors.
"""


def test_drc_counts_each_rule_once_and_skips_zero_counts() -> None:
    summary = parse_drc_summary(DRC_WITH_RESULTS)
    assert summary["violations"] == {
        "RULE.W.2_M2": {"count": 2, "flat": 5},
        "RULE.EN.3.R": {"count": 1, "flat": 1},
    }
    assert (summary["total_results"], summary["total_results_flat"]) == (3, 6)
    assert summary["rulechecks_executed"] == 3
    assert summary["per_rule_sum_matches_total"]
    assert drc_verdict(summary, returncode=0) == "violations"


def test_a_clean_drc_summary_is_clean() -> None:
    summary = parse_drc_summary(DRC_CLEAN)
    assert summary["violations"] == {}
    assert drc_verdict(summary, returncode=0) == "clean"


def test_drc_is_never_clean_without_a_readable_total_or_with_a_tool_failure() -> None:
    assert drc_verdict(parse_drc_summary(""), returncode=0) == "error"
    assert drc_verdict(parse_drc_summary(DRC_CLEAN), returncode=1) == "error"


def test_drc_rule_counts_that_disagree_with_the_total_are_an_error() -> None:
    text = DRC_CLEAN.replace("Generated:     0 (0)", "Generated:     4 (4)")
    summary = parse_drc_summary(text)
    assert not summary["per_rule_sum_matches_total"]
    assert drc_verdict(summary, returncode=0) == "error"


def test_correct_lvs_has_no_mismatch_lines() -> None:
    report = parse_lvs_report(LVS_CORRECT)
    assert report["result"] == "CORRECT"
    assert report["cells"] == [{"result": "CORRECT", "layout": "INV", "source": "INV"}]
    assert report["mismatch_lines"] == []
    assert lvs_verdict(report, returncode=0) == "CORRECT"


def test_incorrect_lvs_lists_discrepancies_counts_and_analysis_once() -> None:
    report = parse_lvs_report(LVS_INCORRECT)
    assert report["result"] == "INCORRECT"
    assert lvs_verdict(report, returncode=0) == "INCORRECT"
    assert report["mismatch_lines"] == [
        "Error: Connectivity errors.",
        "Error: Property errors.",
        "Nets: 5 4 *",
        "Instances: 1 1 1 0 nfet",
        "INCORRECT NETS | 1 Net OUT OUT | X0(0.1000,0.2000):D ** missing connection **",
        "PROPERTY ERRORS | 2 X1(0.5000,0.2000) pfet M1 pfet | w: 1e-06 w: 2e-06 -1e-06",
        "Pin swap error",
        "Swapped pins S and D of LAYOUT instance X0(0.1000,0.2000)[nfet]",
    ]


def test_not_compared_is_read_before_the_shorter_result_words() -> None:
    assert parse_lvs_report(lvs_banner("NOT COMPARED"))["result"] == "NOT COMPARED"


def test_lvs_without_a_result_banner_or_with_a_tool_failure_is_an_error() -> None:
    assert lvs_verdict(parse_lvs_report(""), returncode=0) == "error"
    assert lvs_verdict(parse_lvs_report(LVS_CORRECT), returncode=4) == "error"


def test_extraction_report_body_lines_are_messages() -> None:
    header = "REPORT FILE NAME:  INV.lvs.report.ext\nCALIBRE VERSION:   v0\n\n"
    assert extraction_messages(header) == []
    assert extraction_messages(header + "  WARNING:  Device   M1 is floating\n") == [
        "WARNING: Device M1 is floating"
    ]
