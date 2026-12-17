# Codify Virtuoso Workspace

This repository contains reusable, versioned implementation and local Codex
skills for deterministic Virtuoso work. It is not a Cadence design project and
does not store OA libraries, PDKs, credentials, raw runs, or a design corpus.

## Install

Codify requires Python 3.12 or newer and the `virtuoso-bridge` package. Install
both from source into one virtual environment, so the imported Bridge package
and the `virtuoso-bridge` CLI always come from the same place:

```bash
uv venv .venv --python 3.12
source .venv/bin/activate
uv pip install -e /path/to/virtuoso-bridge-lite -e /path/to/codify-virtuoso
```

`pip install -e` behaves the same way. Use an editable install: the remaining
workflow scripts live in `scripts/`, which a plain wheel does not ship. The
install also provides the `codify` command (`python -m codify_virtuoso` is the
same thing).

## Adapt To A New Environment

A consuming design project must not assume this repository sits in a sibling
directory. Resolve it from the installed package instead:

```python
from codify_virtuoso.paths import script

verifier = script("render/verify_schematic_netlist.py")
```

`CODIFY_ROOT` overrides that resolution and is required after a non-editable
install. Nothing else here carries a site path: the PDK, OA library, Bridge
profile, and run locations are inputs supplied by the consuming project's own
TOML contract.

Before the first Cadence operation on a new machine, report the Python,
package, Bridge, OA, PDK, and run-location facts. The check never contacts
Bridge and never reads the referenced credential file:

```bash
codify workspace check --offline        # this machine only, or the workspace found from here
codify workspace check                  # plus the Bridge probe: profile, CIW, live window
```

It exits non-zero when any check fails. See [The codify command](#the-codify-command).

## The codify command

`codify <group> <verb>` is the one command line over the library. It finds the
workspace from `--workspace PATH`, then `$CODIFY_WORKSPACE`, then the first
`config/project.toml` above the current directory, and records that workspace
(path and SHA-256 of its config) in its output. Every command prints exactly one
JSON object and exits non-zero on failure. Commands that change OA or write runs
do so by default; `--plan` shows what would be read, written and run.

```bash
codify commands                     # the list; `codify commands --json` for the full argument catalog
codify workspace check              # machine + config + Bridge probe
codify maestro run CELL [--manifest FILE]          # fresh L2 readback, then L4 run checked against it
codify maestro create CELL [--manifest FILE] [--overwrite]
codify maestro apply-point CELL SOURCE_DECK [--run]
codify maestro convert-history CELL HISTORY [--view VIEW] [--all]
codify maestro read CELL
codify maestro sync-corners CELL [--manifest FILE]           # L2 readback, sync declared corners, L2 readback
codify maestro sync-switch-view-list CELL [--manifest FILE]
codify maestro validate CELL [--manifest FILE]               # offline
codify spectre campaign CELL [--run-id ID]                   # saved-Maestro export + standalone coordinates
codify emx load                                              # EMX menu into the live session ([emx])
codify emx gds CELL --view LAYOUT_VIEW                       # pin-aware GDS (-pinAttNum 1 + object map) + sha256
codify emx run INPUT_JSON [--replace]                        # one EMX extraction from a codify-emx-run/1 input
codify pex run CELL --spec FILE --layout-view L --schematic-view S [--view calibre_X] [--replace] [--no-check-and-save]
codify layout chain CELL [--data FILE] --schematic-view S [--stages build signoff [emx]] [--replace]
                                                             # committed vdraw layout -> OA -> DRC/LVS (default), -> EMX only when named; <runs>/chain/CELL/<commit12>
                                                             # LVS + xRC -> Calibre View -> terminals/counts -> export
codify schematic create CELL [--manifest FILE] [--structural-parameter NAME=INT]... [--overwrite]
codify schematic validate MANIFEST_PATH [--structural-parameter NAME=INT]...   # offline renderer dry run
codify schematic read CELL [--view VIEW]       # -> designs/CELL/schematic-readback.json (<VIEW>-readback.json)
codify netlist read CELL [--view VIEW]         # -> designs/CELL/netlist-readback.json (<VIEW>-netlist-readback.json)
codify schematic image CELL [--view VIEW] [--output FILE]
codify view delete CELL VIEW --apply           # irreversible; refused while a Maestro session holds it
codify library refresh-readbacks               # every schematic cell's default readbacks + status table
codify library reconcile                       # design dir per OA cell; others to designs/ARCHIVE
codify oa copy --source-library LIB --copy CELL:VIEW:TYPE[:TARGET] --output FILE
codify deck run CASES_JSON RUN_ID [--workers N] [--timeout S] [--replace]
codify deck read RUN_ID --output FILE
```

CELL is a name, never a path; a manifest is a filename inside the cell's design
directory. Paths and evidence names come from `Workspace`
(`src/codify_virtuoso/workspace/project.py`): its defaults match the existing
design-package layout, and a project with another layout overrides them in an
optional `[layout]` table. The Maestro history commands need
`[maestro] results_root` and `psf_bin`. The library functions behind the
commands are in `src/codify_virtuoso/operations/`; task Python may call them
directly.

### EMX memory protection

For a standalone extraction, run `codify emx run INPUT_JSON --plan` on the
solver host to preview its memory budget. `codify emx run INPUT_JSON` then
checks and applies the budget automatically. The same watchdog covers the
standalone extraction stage in `codify layout chain`.

The watchdog reserves 20% of physical RAM (at least 2 GiB). It caps the
solver process group's sampled resident memory at the smaller of 65% of
physical RAM and the available RAM at launch minus that reserve. It checks
both the group and host available RAM about once per second. The runner gives
EMX a soft `--max-memory` target of 85% of the group budget by default. An
explicit `--max-memory` in `solver_options` controls the solver's soft target.
The host and process-group stop thresholds still apply.

On a threshold breach, the runner sends TERM to its solver group, allows five
seconds for it to exit, then sends KILL if needed. The raw run's `manifest.json`
records the thresholds, sampled peak, lowest observed headroom, and stop
reason. Keep the failed run as evidence. For a retry, use a fresh run path or
`--replace` once the previous runner is confirmed stopped. For lower solver
concurrency, use explicit `--parallel` and `--simultaneous-frequencies` values
in `solver_options`.

This is a Linux userspace watchdog. A short allocation spike can happen
between samples, and the watchdog needs a responsive host. A per-job memory
cgroup set up by the host administrator provides kernel-enforced containment.
Runs launched directly from the Virtuoso EMX menu use their own solver setup.

## Agent Entry Points

Agents should read the smallest matching local skill before acting:

| Work | Skill |
| --- | --- |
| Select a workflow and route it to a domain | `core/codify-virtuoso` |
| Apply shared storage, ownership, and evidence policy | `core/codify-core` |
| Create tracked workspace configuration and prove a Bridge connection | `workspace/workspace-bootstrap` |
| Author, render, read back, or diagnose a schematic manifest | `schematic/schematic-manifest-workflow` |
| Author DC operating-point and bias manifests | `simulation/dc-manifest-workflow` |
| Author one-excitation AC transfer manifests | `simulation/ac-manifest-workflow` |
| Author an AC-DUAL schematic and Maestro experiment | `simulation/ac-dual-manifest-workflow` |
| Author two-port S-parameter manifests | `simulation/sp-manifest-workflow` |
| Author DC, AC-transfer, SP, or HB PSF parser specs | `simulation/spectre-psf-parser-spec-workflow` |
| Edit one exported deck (corners, variables, instances, sweeps), run the case matrix, read and curate | `simulation/deck-experiment-workflow` |
| Tune a design in short rounds with an arbiter, strategist, proposer and judge (agents, not a black-box optimizer) | `simulation/agentic-design-team` |
| Create, read back, export, or run a Maestro manifest | `maestro/maestro-manifest-workflow` |
| Capture read-only PDK inventories and device catalogs | `technology/pdk-inventory-catalog` |
| Read an explicitly authorised foreign OA library | `oa/foreign-oa-readonly` |
| Build an approved folder-only release | `release/release-package` |

`core/codify-virtuoso` is the primary router and `core/codify-core` supplies
the policy shared by every domain. The nested folders are the canonical active
skills; no flat compatibility skills are retained. Do not infer a workflow from
retired documents, GUI state, or a previous run.

## Ownership

- `src/`, `scripts/`, `schemas/`, and `tests/` own reusable implementation.
- `.agents/skills/` owns active agent instructions and procedural references.
- A design workspace's one descriptor is `config/project.toml` (written by
  `codify workspace init`, PDK fields left blank to fill); it holds explicit
  identities and paths, never credentials.
- `private/` is ignored local state for real Bridge environment files and
  transient output.

Create each design or reconstruction project in a separate local workspace.
Keep PDK-dependent tests, private designs, captures and simulation artifacts
there. Use synthetic inputs in the public test suite.

## Verify

Run the repository test suite from the verified Bridge environment:

```bash
python -m pytest tests -v
```

Placed schematic manifests may opt into the reusable two-stage instance-box
gate with `"placement_clearance": {"minimum": 0.5}`. The renderer records a
read-only transformed-master preflight before OA mutation and an authoritative
saved-instance result after `dbSave` in the same evidence manifest.
