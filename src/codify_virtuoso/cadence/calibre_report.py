"""Read Calibre DRC summary and LVS comparison reports into compact verdicts.

These parsers know only the Calibre report layout, never a rule deck: rule
names, device types, and cell names are carried through as opaque strings.
"""

from __future__ import annotations

import re
from typing import Any

MAX_MESSAGE_LINES = 40
LVS_RESULTS = ("NOT COMPARED", "INCORRECT", "CORRECT")

DRC_RULECHECK_SECTION = "--- RULECHECK RESULTS STATISTICS"
DRC_RULECHECK_LINE = re.compile(
    r"^RULECHECK\s+(\S+)\s+\.*\s*TOTAL Result Count\s*=\s*(\d+)\s*\((\d+)\)"
)
DRC_TOTAL_RESULTS = re.compile(r"^TOTAL DRC Results Generated:\s*(\d+)\s*\((\d+)\)")
DRC_RULECHECKS_EXECUTED = re.compile(r"^TOTAL DRC RuleChecks Executed:\s*(\d+)")

LVS_CELL_ROW = re.compile(
    r"^\s*(NOT COMPARED|INCORRECT|CORRECT)\s+(\S+)\s+(\S+)\s*$"
)
LVS_UNMATCHED_ROW = re.compile(
    r"^\s*(Ports|Nets|Instances|Total Inst):\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s*(.*)$"
)
LVS_COUNT_MISMATCH_ROW = re.compile(r"^\s*(Ports|Nets|Instances|Total Inst):.*\*\s*$")
LVS_MESSAGE_LINE = re.compile(r"^\s*(ERROR|Error|WARNING|Warning):")
LVS_SECTION_TITLE = re.compile(r"^\s+([A-Z][A-Z ()]*[A-Z)])\s*$")
LVS_DISCREPANCY_ROW = re.compile(r"^\s{1,4}\d+\s{2,}\S")
DISCREPANCY_SECTIONS = ("INCORRECT ", "PROPERTY ERRORS")
DISCREPANCY_DETAIL_LINES = 4
ANALYSIS_SECTION = "DETAILED ERROR ANALYSIS"


# ---------------------------------------------------------------------------
# DRC
# ---------------------------------------------------------------------------

def drc_section_lines(text: str) -> list[str]:
    """Return the per-rule statistics lines, excluding the by-cell repeat."""
    lines = text.splitlines()
    inside = False
    selected: list[str] = []
    for line in lines:
        if not line.startswith("---"):
            if inside:
                selected.append(line)
            continue
        # A section title is "--- NAME"; bare dash rules around it change nothing.
        if line.strip("-").strip():
            inside = line.rstrip() == DRC_RULECHECK_SECTION
    return selected


def parse_drc_summary(text: str) -> dict[str, Any]:
    """Count results per rule check from a Calibre DRC summary report.

    Each count is reported as Calibre prints it: the hierarchical count and the
    flat count in parentheses. Only rule checks with results are listed.
    """
    violations: dict[str, dict[str, int]] = {}
    for line in drc_section_lines(text):
        match = DRC_RULECHECK_LINE.match(line)
        if match and int(match.group(3)) > 0:
            violations[match.group(1)] = {
                "count": int(match.group(2)),
                "flat": int(match.group(3)),
            }

    total = flat_total = executed = None
    for line in text.splitlines():
        if match := DRC_TOTAL_RESULTS.match(line):
            total, flat_total = int(match.group(1)), int(match.group(2))
        elif match := DRC_RULECHECKS_EXECUTED.match(line):
            executed = int(match.group(1))

    listed = sum(item["count"] for item in violations.values())
    return {
        "total_results": total,
        "total_results_flat": flat_total,
        "rulechecks_executed": executed,
        "violating_rulechecks": len(violations),
        "per_rule_sum_matches_total": listed == total,
        "violations": violations,
    }


def drc_verdict(summary: dict[str, Any], returncode: int) -> str:
    """Name the DRC outcome; an unreadable or self-inconsistent summary is an
    error, never clean."""
    if returncode != 0 or summary["total_results"] is None:
        return "error"
    if not summary["per_rule_sum_matches_total"]:
        return "error"
    return "clean" if summary["total_results"] == 0 else "violations"


# ---------------------------------------------------------------------------
# LVS
# ---------------------------------------------------------------------------

def overall_lvs_result(text: str) -> str | None:
    """Read the result banner that follows OVERALL COMPARISON RESULTS."""
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if "OVERALL COMPARISON RESULTS" not in line:
            continue
        for banner in lines[index + 1:]:
            if "CELL  SUMMARY" in banner or "CELL SUMMARY" in banner:
                break
            for result in LVS_RESULTS:
                if result in banner:
                    return result
        return None
    return None


def lvs_cell_rows(text: str) -> list[dict[str, str]]:
    rows = []
    for line in text.splitlines():
        if match := LVS_CELL_ROW.match(line):
            rows.append({
                "result": match.group(1),
                "layout": match.group(2),
                "source": match.group(3),
            })
    return rows


def lvs_sections(text: str) -> list[tuple[str, str]]:
    """Pair each report line with the title of the starred section holding it."""
    lines = text.splitlines()
    section = ""
    paired = []
    for index, line in enumerate(lines):
        previous = lines[index - 1] if index else ""
        match = LVS_SECTION_TITLE.match(line)
        if match and previous.startswith("*****"):
            section = " ".join(match.group(1).split())
        paired.append((section, line))
    return paired


def is_discrepancy_section(section: str) -> bool:
    return section != "INCORRECT OBJECTS" and section.startswith(DISCREPANCY_SECTIONS)


def discrepancy_entry(paired: list[tuple[str, str]], index: int) -> str:
    """Join one numbered discrepancy row with its first detail lines."""
    section, row = paired[index]
    parts = [section, " ".join(row.split())]
    for _, line in paired[index + 1:]:
        stripped = line.strip()
        if LVS_DISCREPANCY_ROW.match(line) or stripped.startswith("*****"):
            break
        if stripped.startswith("-----"):
            if len(parts) > 2:
                break
            continue
        if not stripped or stripped.startswith("---"):
            continue
        parts.append(" ".join(stripped.split()))
        if len(parts) - 2 >= DISCREPANCY_DETAIL_LINES:
            break
    return " | ".join(parts)


def analysis_lines(paired: list[tuple[str, str]]) -> list[str]:
    """Keep the prose findings of the detailed error analysis, not its tables."""
    selected = []
    in_note = False
    for section, line in paired:
        stripped = line.strip()
        if section != ANALYSIS_SECTION or not stripped or stripped == ANALYSIS_SECTION:
            continue
        if stripped.startswith("("):
            in_note = True
        if in_note:
            in_note = not stripped.endswith(")") and not stripped.endswith(").")
            continue
        if "  " in stripped or stripped.startswith(("*", "-")) or stripped.endswith("NAME"):
            continue
        selected.append(stripped)
    return selected


def lvs_mismatch_lines(text: str) -> list[str]:
    """Collect what a reader needs first: error and warning messages, numbered
    discrepancies with their details, starred or unmatched object counts, and
    the prose of the detailed error analysis. Repeats are dropped."""
    paired = lvs_sections(text)
    selected: list[str] = []
    for index, (section, line) in enumerate(paired):
        if LVS_MESSAGE_LINE.match(line) or LVS_COUNT_MISMATCH_ROW.match(line):
            selected.append(" ".join(line.split()))
        elif is_discrepancy_section(section) and LVS_DISCREPANCY_ROW.match(line):
            selected.append(discrepancy_entry(paired, index))
        elif match := LVS_UNMATCHED_ROW.match(line):
            if int(match.group(4)) or int(match.group(5)):
                selected.append(" ".join(line.split()))
    selected += analysis_lines(paired)
    unique = list(dict.fromkeys(selected))
    return unique[:MAX_MESSAGE_LINES]


def parse_lvs_report(text: str) -> dict[str, Any]:
    return {
        "result": overall_lvs_result(text),
        "cells": lvs_cell_rows(text),
        "mismatch_lines": lvs_mismatch_lines(text),
    }


def extraction_messages(text: str) -> list[str]:
    """Return every body line of a circuit extraction report.

    A clean extraction report holds only its header block, which ends at the
    CALIBRE VERSION line; anything after it is an extraction message.
    """
    lines = text.splitlines()
    start = next(
        (index + 1 for index, line in enumerate(lines) if line.startswith("CALIBRE VERSION:")),
        len(lines),
    )
    body = [" ".join(line.split()) for line in lines[start:] if line.strip()]
    return body[:MAX_MESSAGE_LINES]


def lvs_verdict(report: dict[str, Any], returncode: int) -> str:
    """Return CORRECT, INCORRECT, NOT COMPARED, or error."""
    if returncode != 0 or report["result"] is None:
        return "error"
    return report["result"]
