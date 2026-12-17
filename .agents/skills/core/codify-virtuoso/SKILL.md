---
name: codify-virtuoso
description: Route script-supported Cadence Virtuoso work to the matching Codify domain skill while preserving its project, storage, and evidence boundaries.
---

# Codify Virtuoso

Use this skill to choose a Codify workflow. Read
[`codify-core`](../codify-core/SKILL.md) first for the shared storage,
ownership, provenance, verification-level, and failure-preservation policy.

Links in this skill are relative to its real directory. If it was installed
as a symlink, resolve the symlink first (`realpath`) before following them.

## Route By Work

| Work | Canonical skill |
| --- | --- |
| Create or validate the project/Bridge workspace | [`workspace-bootstrap`](../../workspace/workspace-bootstrap/SKILL.md) |
| Author, render, inspect, or diagnose a schematic manifest | [`schematic-manifest-workflow`](../../schematic/schematic-manifest-workflow/SKILL.md) |
| Draw, review, rework, or build a schematic with explicit placement and real wires (Virtuoso Draw) | `virtuoso-draw` (shipped with Virtuoso Draw; its "In a Codify design workspace" section) |
| Author DC operating-point and bias manifests | [`dc-manifest-workflow`](../../simulation/dc-manifest-workflow/SKILL.md) |
| Author one-excitation AC transfer manifests | [`ac-manifest-workflow`](../../simulation/ac-manifest-workflow/SKILL.md) |
| Build a two-port AC-DUAL schematic and Maestro experiment | [`ac-dual-manifest-workflow`](../../simulation/ac-dual-manifest-workflow/SKILL.md) |
| Author two-port S-parameter manifests | [`sp-manifest-workflow`](../../simulation/sp-manifest-workflow/SKILL.md) |
| Author single-tone harmonic-balance manifests (fundamental, harmonics, drive sweep, compression) | [`hb-manifest-workflow`](../../simulation/hb-manifest-workflow/SKILL.md) |
| Author DC, AC-transfer, SP, or HB PSF parser specs | [`spectre-psf-parser-spec-workflow`](../../simulation/spectre-psf-parser-spec-workflow/SKILL.md) |
| Edit one exported deck (corners, variables, instances, sweeps), run the case matrix, read and curate | [`deck-experiment-workflow`](../../simulation/deck-experiment-workflow/SKILL.md) |
| Tune a design in short rounds with an arbiter, strategist, proposer and judge (agents, not a black-box optimizer) | [`agentic-design-team`](../../simulation/agentic-design-team/SKILL.md) |
| Place EMX ground ports and reference, wire them in the parent, and check port inductance / DC paths / hierarchy / warnings | [`emx-ground-ports`](../../layout/emx-ground-ports/SKILL.md) |
| Look at a layout area as exact numbers (grids, free strips, gaps, slivers, jogs) and edit it in one call: fill, extend, chop, vias, stretch (F9 desk) | [`layout-edit-tools`](../../layout/layout-edit-tools/SKILL.md) |
| Improve a physical layout against its extracted (PEX + EMX) response with a team of agents in short rounds | [`agentic-layout-team`](../../layout/agentic-layout-team/SKILL.md) |
| Create, read back, export, or run a Maestro manifest | [`maestro-manifest-workflow`](../../maestro/maestro-manifest-workflow/SKILL.md) |
| Capture a read-only PDK inventory and device catalog, or the evaluated layout PCells (pins, shapes) of PDK devices | [`pdk-inventory-catalog`](../../technology/pdk-inventory-catalog/SKILL.md) |
| Inspect an authorized OA library without its PDK | [`foreign-oa-readonly`](../../oa/foreign-oa-readonly/SKILL.md) |
| Assemble an explicit folder-only release | [`release-package`](../../release/release-package/SKILL.md) |

Commands without a domain skill yet:

Before selecting a native EMX model type, read
[`EMX_DEVICE_SELECTION.md`](../../../../scripts/run/EMX_DEVICE_SELECTION.md).
Choose from `cadence/emx_catalog.py` using saved topology, terminal roles,
shield/tap connectivity, excitation, symmetry, and common-mode requirements.
Record the selection reason before execution. Never choose from port count
alone or pass a raw ModelGen topology as the native device name. The catalog
is already captured from EMX; do not generate another inventory for selection.

| Work | Command |
| --- | --- |
| Check one layout with Calibre DRC and LVS in batch (no Virtuoso session) and get one JSON verdict | `codify signoff check CELL [--layout-view V] [--schematic-view V] [--manifest FILE] [--stages drc lvs] [--replace]`; the manifest (default `signoff_required.json` in the design dir) owns decks, tools, environment and `stages.drc.summary_report`; one fixed run folder per cell and layout view (`<runs root>/signoff/CELL/VIEW`), the verdict copied to `designs/CELL/signoff/VIEW.json`; `--replace` replaces both and keeps a replaced failed verdict under `signoff/earlier/`; exit 0 only when DRC is clean and LVS is CORRECT; a layout without a schematic uses `--stages drc` |
| Run Calibre DRC, LVS and PEX (xRC) for one cell from its manifest | `codify signoff run CELL [RUN_ID] [--manifest FILE]`; manifest default `signoff.json`, run ID default `CELL-signoff-default`, run directory `<runs root>/signoff/RUN_ID` (never reused); needs a live Bridge session for the CDL export |
| Generate a Calibre View from a CALIBREVIEW PEX netlist, inside Virtuoso | `codify signoff calibre-view CELL --netlist <pex> [--cellmap <pdk cellmap>] [--view calibre] [--library LIB]` (cellmap default `[signoff] calibre_cellmap`); run directory `<runs root>/pex/CELL/VIEW`; `--replace` releases and deletes an existing view of that name first |
| Native PEX of one layout view: LVS + xRC (DRC off), LVS CORRECT, Calibre View, terminals and device counts, Virtuoso netlist export | `codify pex run CELL --spec FILE --layout-view L --schematic-view S [--view calibre_X]`; the spec is a signoff template with LVS + PEX (CALIBREVIEW) stages, a filename in the design dir (default `pex_required.json`) or a path; raw folders `<runs root>/pex/CELL/L` and `<runs root>/pex/CELL/calibre_X`, record `designs/CELL/pex/calibre_X.json`; `--replace` keeps earlier folders and record as `-superseded-<UTC>` and regenerates the view; `--no-check-and-save` skips the Check and Save of the generated view, which for a large extracted view (several MB) blocks the live Virtuoso for tens of minutes (same flag on `codify signoff calibre-view`); checking ports and counts is the caller's |
| Pin-aware GDS of one layout view for EMX | `codify emx gds CELL --view L`; strmout with `-pinAttNum 1` and `[emx] objectmap` (EMX `--cadence-pins=1` finds no port without them) into `<runs root>/emx/CELL/L-gds-<UTC>`; prints the GDS path and sha256. PCell sub-master names (`*_CDNS_<n>`) change on every export, so the hash changes while the geometry does not |
| Evaluate a committed vdraw layout: build in OA, DRC/LVS, and EMX only when asked | `codify layout chain CELL [--data FILE] [--view V] --schematic-view S [--stages build signoff [emx]] [--signoff FILE] [--emx FILE] [--replace]`; default stages `build signoff`. **EMX is slow: add `emx` only when the user asks for it or the EM response (S-parameters, L/Q, coupling) is the measurement being decided, never as a routine check after every layout edit**; the data (default `designs/CELL/layout.json`) must be tracked and unmodified in git; stages run in order and the first failure stops (readback must equal the plan, DRC clean, LVS CORRECT); one folder per layout commit `<runs root>/chain/CELL/<commit12>/` (build, signoff, emx-gds, emx) with `chain.json`, copied to `designs/CELL/chain/<commit12>.json`; EMX settings `designs/CELL/emx.json` = `{ports, sweep_Hz, solver_options}`, executable, process file and key from `[emx]`; vdraw from `[layout] vdraw_source` when not installed |
| One EMX extraction | `codify emx run INPUT_JSON [--replace]`; the input (`codify-emx-run/1`: gds_file + gds_sha256, ports, sweep, solver options, raw_run) is explicit; refuses an existing raw_run unless `--replace`, which keeps it as `-superseded-<UTC>` (completed) or `-failed-<UTC>` |
| Load the configured Cadence EMX layout interface into the verified live session | `codify emx load`; evidence `evidence/emx-interface/emx-interface-<UTC>.json` in the workspace; `[emx]` in the project configuration owns the installation and process identity; loading the interface is not an EM solve |

Use `virtuoso` before an OA, cellview, Maestro, SKILL, or Bridge operation.
Use `spectre` for standalone netlist-driven simulations and `netlist` for
semantic netlist curation. These are distinct workflows; do not substitute GUI
state, `latest`, or modification time for explicit identities.

Choose the lowest verification level that answers the request. Preserve active
and failed runs, and stop on ambiguous design, setup, deck, raw-result, or
provenance identity.
