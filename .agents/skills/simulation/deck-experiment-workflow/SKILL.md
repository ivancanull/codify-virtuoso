---
name: deck-experiment-workflow
description: Run and report a deck-level Spectre experiment - edit one explicit exported deck (PVT corners, design variables, instance or subcircuit substitutions, sweep grids, simulator options), run the case matrix as retained standalone jobs, read values through the consuming project's metric contract, and curate tables and figures.
---

# Deck Experiment Workflow

Use this skill when a question can be answered by editing an existing,
verified deck as text and running the variants: process and temperature
corners, a bias or reference-current sweep, a changed instance or subcircuit,
a finer HB power grid, a different `pivrel`. The deck comes from one explicit
identity: a named Maestro history point's exported netlist, or a design
freeze's retained netlist. It does not come from `latest`, GUI focus, or a
glob.

It does not own OA changes (use the schematic and Maestro skills), new
testbenches, or optimizer campaigns (`standalone-spectre-manifest-workflow`
and the consuming project's engine). It owns the edit, the run, the generic
readout and the curation rules; the physical meaning of every value stays in
the consuming project's metric contract.

## The six steps

1. **Identify the source deck** per test by path and record its SHA-256; the
   run manifest keeps both. One deck per named test (`dc_op`, `sp_4port`,
   `hb_diff`, ...), each with the raw files it must produce.
2. **Declare the edits** per case in the forms of
   [deck edits](references/deck-edits.md). Every edit matches exactly once;
   an absent or ambiguous target is an error, never a silent no-op. Validate a
   new edit class once against a deck Maestro made for the same condition: the
   diff must show only the intended lines.
3. **Build the run** with `codify deck run` (`--plan` validates every edit
   offline first; or the Python
   API in [running](references/running.md)). A run root that exists is
   refused unless it is the experiment's one replaceable default run; every
   other run is immutable evidence, failures included.
4. **Run** the case x test matrix in parallel. A failed or timed-out job is a
   result and stays with its logs; nothing is retried automatically. Size the
   timeout for the slowest job (slow-corner HB can need hours).
5. **Read** generically with `codify deck read` (status, DC
   scalars, device operating points, sweep-point inventory), then compute the
   contract values on the consuming project's side as
   [readout](references/readout.md) describes. A missing test is reported as
   missing, never filled in.
6. **Curate** per [reporting](references/reporting.md): a JSON record that
   names the run, the source decks, the edits and every resolved variable per
   case; a Markdown table; the figures the project's conventions require.
   HTML only when the project asks for a report page.

Re-reading an existing run with a changed readout is step 5 again on the same
run root, without simulation; say so in the curated record.

## What the pieces are

| Piece | Owns |
| --- | --- |
| `codify_virtuoso.cadence.deck_edit` | statement-scoped edits of a deck text, each exactly once |
| `codify_virtuoso.cadence.deck_runner` | the case x test run, its layout and manifests, parallel execution through the same Spectre invocation as the coordinate campaign |
| `codify_virtuoso.cadence.deck_readout` | DC scalars, STRUCT operating points, sweep-point inventory and prefix links; no circuit meaning |
| `codify_virtuoso.operations.deck` | the cases-file loader, the run and the generic readout over the three |
| `codify deck run`, `codify deck read` | the commands over that module |

Read `core/codify-core` for storage, provenance and failure policy before the
first run in a project.
