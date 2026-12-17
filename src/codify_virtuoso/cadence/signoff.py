"""Drive Calibre DRC, LVS, and parasitic extraction from one declared manifest.

This module is PDK and design independent. It owns the mechanics only: exporting
an OA layout and schematic, generating the SVRF/TVF wrapper decks, running the
Calibre passes, and recording per-stage evidence. Every deck path, environment
variable name, and tool location arrives from the caller's manifest, so a
different PDK is a different manifest rather than a change here.

Manifest strings may use the placeholders ``{cell}``, ``{gds}``, ``{cdl}``, and
``{run_dir}``. Shell variables such as ``$TECHDIR_LVS`` are left untouched and
expand when the generated csh driver runs.
"""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import calibre_report
from .device_reader import require_identifier

STAGE_ORDER = ("drc", "lvs", "pex")
CHECK_STAGES = ("drc", "lvs")
REQUIRED_OA_KEYS = ("library", "cell", "layout_view", "schematic_view")
CDL_VIEW_LIST = ("auCdl", "schematic")
CDL_STOP_LIST = ("auCdl",)


@dataclass(frozen=True)
class SignoffTools:
    """Tool locations and the shell environment every stage inherits."""

    calibre_home: Path
    cadence_bin: Path
    shell_init: Path | None = None
    setenv: dict[str, str] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Manifest
# ---------------------------------------------------------------------------

def validate_manifest(manifest: dict[str, Any]) -> dict[str, Any]:
    """Check the identity and tool fields a signoff run cannot proceed without."""
    if not manifest.get("run_id"):
        raise ValueError("signoff manifest must name an explicit run_id")

    oa = manifest.get("oa", {})
    missing = [key for key in REQUIRED_OA_KEYS if not oa.get(key)]
    if missing:
        raise ValueError(f"signoff manifest oa is missing: {missing}")
    require_identifier(oa["cell"], "cell")

    layermap = Path(manifest.get("stream", {}).get("layermap", ""))
    if not layermap.is_file():
        raise FileNotFoundError(f"stream layermap is absent: {layermap}")

    tools = manifest.get("tools", {})
    calibre = Path(tools.get("calibre_home", "")) / "bin" / "calibre"
    if not calibre.is_file():
        raise FileNotFoundError(f"calibre binary is absent: {calibre}")
    cadence_bin = Path(tools.get("cadence_bin", ""))
    if not (cadence_bin / "strmout").exists():
        raise FileNotFoundError(f"strmout is absent under cadence_bin: {cadence_bin}")

    enabled = [
        name for name in STAGE_ORDER
        if manifest.get("stages", {}).get(name, {}).get("enabled")
    ]
    if not enabled:
        raise ValueError("signoff manifest enables no stage")
    for name in enabled:
        if not manifest["stages"][name].get("rules"):
            raise ValueError(f"stage {name} does not name a rules deck")

    return manifest


def read_tools(manifest: dict[str, Any]) -> SignoffTools:
    tools = manifest["tools"]
    shell_init = tools.get("shell_init")
    return SignoffTools(
        calibre_home=Path(tools["calibre_home"]),
        cadence_bin=Path(tools["cadence_bin"]),
        shell_init=Path(shell_init) if shell_init else None,
        setenv=dict(tools.get("setenv", {})),
    )


def expand(value: str, context: dict[str, str]) -> str:
    """Substitute the run placeholders, leaving shell variables for csh."""
    return value.format(**context)


def tcl_path(value: str) -> str:
    """Rewrite $VAR into $env(VAR) for use in a TVF deck.

    SVRF inside a VERBATIM block expands $VAR itself, but the surrounding TVF is
    Tcl, where a bare $VAR is an undefined Tcl variable rather than an
    environment lookup.
    """
    return re.sub(r"\$([A-Za-z_][A-Za-z0-9_]*)", r"$env(\1)", value)


# ---------------------------------------------------------------------------
# Shell driver
# ---------------------------------------------------------------------------

def csh_prelude(tools: SignoffTools, context: dict[str, str]) -> str:
    """Bind the tool environment shared by every stage of this run."""
    lines = ["#!/bin/tcsh -f"]
    if tools.shell_init:
        lines.append(f"source {tools.shell_init}")
    lines += [
        f"setenv CALIBRE_HOME {tools.calibre_home}",
        "setenv MGC_HOME $CALIBRE_HOME",
        f"set path = ($CALIBRE_HOME/bin {tools.cadence_bin} $path)",
    ]
    lines += [
        f"setenv {name} {expand(value, context)}"
        for name, value in tools.setenv.items()
    ]
    return "\n".join(lines) + "\n"


def run_csh(run_dir: Path, name: str, body: str) -> dict[str, Any]:
    """Write one csh driver, execute it in the run directory, and keep its log."""
    script = run_dir / f"{name}.csh"
    log = run_dir / f"{name}.log"
    script.write_text(body)
    script.chmod(0o755)

    started = datetime.now(UTC)
    with log.open("w", encoding="utf-8") as handle:
        completed = subprocess.run(
            [str(script)],
            cwd=run_dir,
            stdin=subprocess.DEVNULL,
            stdout=handle,
            stderr=subprocess.STDOUT,
            check=False,
        )

    return {
        "stage": name,
        "script": str(script),
        "log": str(log),
        "returncode": completed.returncode,
        "status": "completed" if completed.returncode == 0 else "failed",
        "started_at_utc": started.isoformat(),
        "finished_at_utc": datetime.now(UTC).isoformat(),
    }


def stage_setenv(stage: dict[str, Any], context: dict[str, str]) -> list[str]:
    return [
        f"setenv {name} {expand(str(value), context)}"
        for name, value in stage.get("setenv", {}).items()
    ]


# ---------------------------------------------------------------------------
# OA exports
# ---------------------------------------------------------------------------

def export_gds(
    manifest: dict[str, Any],
    tools: SignoffTools,
    run_dir: Path,
    cds_lib: Path,
    context: dict[str, str],
) -> dict[str, Any]:
    """Stream the named layout view out with the caller's layer map."""
    oa = manifest["oa"]
    stream = manifest["stream"]
    gds = Path(context["gds"])

    body = csh_prelude(tools, context) + (
        f"strmout -library {oa['library']} \\\n"
        f"        -topCell {oa['cell']} \\\n"
        f"        -view {oa['layout_view']} \\\n"
        f"        -strmFile {gds} \\\n"
        f"        -layerMap {stream['layermap']} \\\n"
        f"        -cdslib {cds_lib} \\\n"
        f"        -logFile {run_dir}/strmout.log \\\n"
        f"        -hierDepth {stream.get('hier_depth', 32)}\n"
    )

    record = run_csh(run_dir, "export_gds", body)
    record["gds"] = str(gds)
    record["produced"] = gds.is_file()
    return record


def export_cdl(
    client: Any,
    manifest: dict[str, Any],
    tools: SignoffTools,
    run_dir: Path,
    cds_lib: Path,
    context: dict[str, str],
) -> dict[str, Any]:
    """Netlist the named schematic view to CDL for the source side of LVS."""
    oa = manifest["oa"]
    # Do NOT create si_dir here. simInitEnvWithArgs raises a modal asking
    # "Run Directory ... exists but has not been used in SE. Initialize
    # simulation environment?" whenever the directory already exists, which
    # blocks the SKILL channel. Letting SE create it keeps the call silent.
    si_dir = run_dir / "si_cdl"

    # simInitEnvWithArgs can raise a modal "Initialize Simulation Environment"
    # window, which blocks the SKILL channel until it is dismissed. Recover
    # instead of failing, then judge the call by whether si.env was written.
    init_skill = (
        f'simInitEnvWithArgs("{si_dir}" "{oa["library"]}" "{oa["cell"]}" '
        f'"{oa["schematic_view"]}" "auCdl" nil)'
    )
    dialog_dismissed = False
    try:
        client.execute_skill(init_skill, timeout=120)
    except Exception:
        client.dismiss_dialog()
        dialog_dismissed = True

    if not (si_dir / "si.env").is_file():
        raise RuntimeError(
            f"simInitEnvWithArgs wrote no si.env under {si_dir}; "
            f"dialog_dismissed={dialog_dismissed}"
        )
    # The session's view lists are whatever ADE last set; ADE keeps them as one
    # space-joined string, which makes auCdl skip every device. Pin the auCdl lists.
    cdl_setup = manifest["stages"]["lvs"].get("cdl", {})
    fix_si_env_view_lists(
        si_dir / "si.env",
        list(cdl_setup.get("view_list", CDL_VIEW_LIST)),
        list(cdl_setup.get("stop_list", CDL_STOP_LIST)),
    )

    body = csh_prelude(tools, context) + (
        f"cd {si_dir}\n"
        f"si -batch -cdslib {cds_lib} -command netlist\n"
    )

    record = run_csh(run_dir, "export_cdl", body)
    netlist = si_dir / "netlist"
    cdl = Path(context["cdl"])
    if netlist.is_file():
        cdl.write_text(netlist.read_text())
    record["cdl"] = str(cdl)
    record["produced"] = cdl.is_file()
    record["dialog_dismissed"] = dialog_dismissed
    return record


def fix_si_env_view_lists(path: Path, view_list: list[str], stop_list: list[str]) -> None:
    """Replace every simViewList / simStopList line of an si.env with the given lists."""
    views = " ".join(f'"{name}"' for name in view_list)
    stops = " ".join(f'"{name}"' for name in stop_list)
    lines = []
    for line in path.read_text().splitlines():
        if line.lstrip().startswith("simViewList"):
            line = f"simViewList = '({views})"
        elif line.lstrip().startswith("simStopList"):
            line = f"simStopList = '({stops})"
        lines.append(line)
    path.write_text("\n".join(lines) + "\n")


def cdl_si_env(
    library: str,
    cell: str,
    view: str,
    view_list: list[str],
    stop_list: list[str],
) -> str:
    """Write the si.env a batch auCdl netlist reads, without a Virtuoso session."""
    views = " ".join(f'"{name}"' for name in view_list)
    stops = " ".join(f'"{name}"' for name in stop_list)
    return (
        f'simLibName = "{library}"\n'
        f'simCellName = "{cell}"\n'
        f'simViewName = "{view}"\n'
        'simSimulator = "auCdl"\n'
        "simNotIncremental = 't\n"
        "simReNetlistAll = 't\n"
        f"simViewList = '({views})\n"
        f"simStopList = '({stops})\n"
        "simNetlistHier = 't\n"
    )


def export_cdl_batch(
    manifest: dict[str, Any],
    tools: SignoffTools,
    run_dir: Path,
    cds_lib: Path,
    context: dict[str, str],
) -> dict[str, Any]:
    """Netlist the schematic view to CDL with ``si -batch`` alone.

    Unlike :func:`export_cdl`, nothing runs in the live Virtuoso session: the
    si.env is written here, so no SE initialization dialog can appear. The
    manifest may declare ``stages.lvs.cdl.view_list`` and ``stop_list``.
    """
    oa = manifest["oa"]
    cdl_setup = manifest["stages"]["lvs"].get("cdl", {})
    si_dir = run_dir / "si_cdl"
    si_dir.mkdir()
    (si_dir / "si.env").write_text(cdl_si_env(
        oa["library"],
        oa["cell"],
        oa["schematic_view"],
        list(cdl_setup.get("view_list", CDL_VIEW_LIST)),
        list(cdl_setup.get("stop_list", CDL_STOP_LIST)),
    ))

    body = csh_prelude(tools, context) + (
        f"cd {si_dir}\n"
        f"si -batch -cdslib {cds_lib} -command netlist\n"
    )

    record = run_csh(run_dir, "export_cdl", body)
    netlist = si_dir / "netlist"
    cdl = Path(context["cdl"])
    if netlist.is_file():
        cdl.write_text(netlist.read_text())
    record["cdl"] = str(cdl)
    record["produced"] = cdl.is_file()
    return record


# ---------------------------------------------------------------------------
# Stages
# ---------------------------------------------------------------------------

def run_drc(
    manifest: dict[str, Any],
    tools: SignoffTools,
    run_dir: Path,
    context: dict[str, str],
) -> dict[str, Any]:
    """Run the caller's DRC deck with the batch bindings its manifest declares."""
    stage = manifest["stages"]["drc"]
    flags = " ".join(stage.get("flags", ["-64", "-drc", "-hier"]))

    body = (
        csh_prelude(tools, context)
        + "\n".join(stage_setenv(stage, context))
        + f"\ncalibre {flags} {expand(stage['rules'], context)}\n"
    )
    return run_csh(run_dir, "drc", body)


def write_tvf_wrapper(
    path: Path,
    rules: str,
    statements: list[str],
) -> Path:
    """Emit a TVF deck that binds run-specific SVRF and sources the PDK rules.

    The wrapper deliberately carries no MASK SVDB statement: PDK LVS decks own
    that and key it off their own switches, so a duplicate here conflicts.
    """
    body = "\n".join(statements)
    path.write_text(
        "#! tvf\n"
        "namespace import tvf::*\n"
        "tvf::VERBATIM {\n"
        f"{body}\n"
        "}\n"
        f'source "{tcl_path(rules)}"\n'
    )
    return path


def run_lvs(
    manifest: dict[str, Any],
    tools: SignoffTools,
    run_dir: Path,
    context: dict[str, str],
) -> dict[str, Any]:
    """Run hierarchical LVS against the exported layout and source netlist."""
    oa = manifest["oa"]
    stage = manifest["stages"]["lvs"]
    flags = " ".join(stage.get("flags", ["-64", "-lvs", "-hier"]))

    deck = write_tvf_wrapper(
        run_dir / "lvs.cal",
        expand(stage["rules"], context),
        [
            f'LAYOUT PATH "{context["gds"]}"',
            f"LAYOUT PRIMARY {oa['cell']}",
            f"LAYOUT SYSTEM {manifest['stream'].get('system', 'GDSII')}",
            f'SOURCE PATH "{context["cdl"]}"',
            f"SOURCE PRIMARY {oa['cell']}",
            f"SOURCE SYSTEM {stage.get('source_system', 'SPICE')}",
            f'LVS REPORT "{oa["cell"]}.lvs.report"',
        ],
    )

    body = (
        csh_prelude(tools, context)
        + "\n".join(stage_setenv(stage, context))
        + f"\ncalibre {flags} {deck}\n"
    )

    record = run_csh(run_dir, "lvs", body)
    record["deck"] = str(deck)
    record["report"] = str(run_dir / f"{oa['cell']}.lvs.report")
    record["svdb"] = str(run_dir / "svdb")
    return record


def run_pex(
    manifest: dict[str, Any],
    tools: SignoffTools,
    run_dir: Path,
    context: dict[str, str],
) -> dict[str, Any]:
    """Run the extraction passes the caller's manifest lists, in order."""
    oa = manifest["oa"]
    stage = manifest["stages"]["pex"]
    fmt = stage.get("netlist_format", "DSPF")
    # The extraction output name is declarable, so a run can match a reference
    # flow's file naming instead of being forced to <cell>.<format>.
    filename = stage.get("netlist_filename", f"{oa['cell']}.{fmt.lower()}")
    netlist = run_dir / expand(filename, context)

    techfile = expand(stage["techfile"], context)
    # A techfile naming a shell variable is resolved by SVRF at run time, so it
    # can only be checked here when the manifest gives a literal path.
    if "$" not in techfile and not Path(techfile).is_file():
        raise FileNotFoundError(f"extraction techfile is absent: {techfile}")

    statements = [
        f'LAYOUT PATH "{context["gds"]}"',
        f"LAYOUT PRIMARY {oa['cell']}",
        f"LAYOUT SYSTEM {manifest['stream'].get('system', 'GDSII')}",
        f'INCLUDE "{techfile}"',
        f"PEX EXTRACT TEMPERATURE {stage.get('temperature', 25)}",
        f'PEX NETLIST "{netlist.name}" {fmt} {stage.get("netlist_options", "LAYOUTNAMES")}',
        "PEX NETLIST LPE USING EXTMODE YES",
        f'PEX REPORT "{oa["cell"]}.pex.report" LAYOUTNAMES',
        f'LVS REPORT "{oa["cell"]}.pex.lvs.report"',
    ]
    if stage.get("ba_mapfile"):
        statements.insert(-2, f'PEX BA MAPFILE "{expand(stage["ba_mapfile"], context)}"')
    statements += list(stage.get("extra_statements", []))

    deck = write_tvf_wrapper(
        run_dir / "pex.cal", expand(stage["rules"], context), statements
    )

    passes = stage.get("passes", ["-64 -xrc -phdb", "-64 -xrc -pdb -rcc", "-64 -xrc -fmt -all"])
    body = (
        csh_prelude(tools, context)
        + "\n".join(stage_setenv(stage, context))
        + "\n"
        + "".join(f"calibre {flags} {deck}\n" for flags in passes)
    )

    record = run_csh(run_dir, "pex", body)
    record["deck"] = str(deck)
    record["netlist"] = str(netlist)
    record["produced"] = netlist.is_file()
    record["report"] = str(run_dir / f"{oa['cell']}.pex.report")
    return record


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------

def run_signoff(
    client: Any,
    *,
    manifest: dict[str, Any],
    run_dir: Path,
    cds_lib: Path,
) -> dict[str, Any]:
    """Export the OA views, then run each enabled stage, preserving every log.

    A Calibre nonzero exit is recorded rather than raised, so a later stage is
    still attempted and no failed log is discarded. An absent export is fatal,
    because the stages downstream would otherwise read stale or missing input.
    """
    validate_manifest(manifest)
    tools = read_tools(manifest)
    oa = manifest["oa"]

    context = {
        "cell": oa["cell"],
        "run_dir": str(run_dir),
        "gds": str(run_dir / f"{oa['cell']}.gds"),
        "cdl": str(run_dir / f"{oa['cell']}.cdl"),
    }

    enabled = [
        name for name in STAGE_ORDER
        if manifest["stages"].get(name, {}).get("enabled")
    ]
    stages: dict[str, Any] = {}

    stages["export_gds"] = export_gds(manifest, tools, run_dir, cds_lib, context)
    if not stages["export_gds"]["produced"]:
        raise RuntimeError(f"GDS export produced no file; see {stages['export_gds']['log']}")

    if "lvs" in enabled:
        stages["export_cdl"] = export_cdl(client, manifest, tools, run_dir, cds_lib, context)
        if not stages["export_cdl"]["produced"]:
            raise RuntimeError(
                f"CDL export produced no file; see {stages['export_cdl']['log']}"
            )

    if "drc" in enabled:
        stages["drc"] = run_drc(manifest, tools, run_dir, context)
    if "lvs" in enabled:
        stages["lvs"] = run_lvs(manifest, tools, run_dir, context)
    if "pex" in enabled:
        stages["pex"] = run_pex(manifest, tools, run_dir, context)

    failed = [name for name, record in stages.items() if record.get("status") == "failed"]

    return {
        "run_dir": str(run_dir),
        "enabled_stages": enabled,
        "context": context,
        "stages": stages,
        "failed_stages": failed,
        "status": "completed" if not failed else "completed_with_failures",
    }


# ---------------------------------------------------------------------------
# DRC + LVS check (batch only, no Virtuoso session)
# ---------------------------------------------------------------------------

def check_manifest(
    manifest: dict[str, Any],
    *,
    run_id: str,
    stages: list[str],
    oa_overrides: dict[str, str],
) -> dict[str, Any]:
    """Derive the effective manifest of one check run.

    The run identity comes from the run directory, the requested stages are the
    only enabled ones (extraction is never part of a check), and any explicit
    OA identity given on the command line replaces the manifest's.
    """
    unknown = [name for name in stages if name not in CHECK_STAGES]
    if unknown or not stages:
        raise ValueError(f"check stages must be drawn from {CHECK_STAGES}: {stages}")

    effective = json_copy(manifest)
    effective["run_id"] = run_id
    effective.setdefault("oa", {}).update(oa_overrides)
    for name in STAGE_ORDER:
        if name in effective.get("stages", {}):
            effective["stages"][name]["enabled"] = name in stages
    for name in stages:
        if name not in effective.get("stages", {}):
            raise ValueError(f"manifest declares no {name} stage")
    if "drc" in stages and not effective["stages"]["drc"].get("summary_report"):
        raise ValueError("stages.drc.summary_report must name the DRC summary report file")
    return validate_manifest(effective)


def json_copy(value: Any) -> Any:
    return json.loads(json.dumps(value))


def read_text(path: Path) -> str | None:
    return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else None


def summarize_drc(record: dict[str, Any], report: Path) -> dict[str, Any]:
    text = read_text(report)
    summary = calibre_report.parse_drc_summary(text or "")
    return {
        "verdict": calibre_report.drc_verdict(summary, record["returncode"]),
        "report": str(report),
        "report_present": text is not None,
        "log": record["log"],
        "returncode": record["returncode"],
        **summary,
    }


def summarize_lvs(record: dict[str, Any]) -> dict[str, Any]:
    report = Path(record["report"])
    extraction = Path(f"{report}.ext")
    text = read_text(report)
    parsed = calibre_report.parse_lvs_report(text or "")
    return {
        "verdict": calibre_report.lvs_verdict(parsed, record["returncode"]),
        "report": str(report),
        "report_present": text is not None,
        "extraction_report": str(extraction),
        "extraction_messages": calibre_report.extraction_messages(read_text(extraction) or ""),
        "log": record["log"],
        "returncode": record["returncode"],
        **parsed,
    }


def run_drc_lvs_check(
    *,
    manifest: dict[str, Any],
    run_dir: Path,
    cds_lib: Path,
) -> dict[str, Any]:
    """Stream out, netlist, and run the enabled DRC and LVS stages in batch.

    Every export runs as a shell tool, so no live Virtuoso session is touched.
    A failed export ends the run with an error verdict for the stages that
    needed it; a Calibre failure is recorded and the other stage still runs.
    """
    tools = read_tools(manifest)
    oa = manifest["oa"]
    context = {
        "cell": oa["cell"],
        "run_dir": str(run_dir),
        "gds": str(run_dir / f"{oa['cell']}.gds"),
        "cdl": str(run_dir / f"{oa['cell']}.cdl"),
    }
    enabled = [
        name for name in CHECK_STAGES
        if manifest["stages"].get(name, {}).get("enabled")
    ]
    records: dict[str, Any] = {}
    summary: dict[str, Any] = {}

    records["export_gds"] = export_gds(manifest, tools, run_dir, cds_lib, context)
    if not records["export_gds"]["produced"]:
        error = {"verdict": "error", "error": f"GDS export failed; see {records['export_gds']['log']}"}
        return {"context": context, "stages": records, "checks": {name: error for name in enabled}}

    if "drc" in enabled:
        records["drc"] = run_drc(manifest, tools, run_dir, context)
        report = run_dir / expand(manifest["stages"]["drc"]["summary_report"], context)
        summary["drc"] = summarize_drc(records["drc"], report)

    if "lvs" in enabled:
        records["export_cdl"] = export_cdl_batch(manifest, tools, run_dir, cds_lib, context)
        if records["export_cdl"]["produced"]:
            records["lvs"] = run_lvs(manifest, tools, run_dir, context)
            summary["lvs"] = summarize_lvs(records["lvs"])
        else:
            summary["lvs"] = {
                "verdict": "error",
                "error": f"CDL export failed; see {records['export_cdl']['log']}",
            }

    return {"context": context, "stages": records, "checks": summary}


def check_passed(checks: dict[str, Any]) -> bool:
    expected = {"drc": "clean", "lvs": "CORRECT"}
    return bool(checks) and all(
        result.get("verdict") == expected[name] for name, result in checks.items()
    )
