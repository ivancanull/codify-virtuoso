---
name: standalone-spectre-manifest-workflow
description: Author standalone Spectre campaign and coordinate manifests for hash-bound saved-Maestro exports, parallel raw execution, and future task-specific parsing.
---

# Standalone Spectre Manifest Workflow

Use this skill when a saved Maestro view must be exported once and evaluated at
multiple standalone Spectre coordinates. It owns only manifest authoring and
raw-run execution contracts; it does not define PSF metrics, curation, or an
optimizer objective.

1. Bind the campaign to explicit library, cell, `maestro` view, and named
   tests. At execution, the runner reads that current named OA view once and
   freezes an immutable readback in the new run directory. Never choose a test
   through GUI focus, filesystem `latest`, or a historical readback path.
2. Define every required raw artifact per named test. The runner treats missing
   artifacts as a simulation failure but never interprets their electrical
   meaning.
3. Keep all parameter overrides in the coordinate file. The campaign has no
   duplicate coordinate interface; each override is checked against the
   exported deck when it is rendered. Do not add worker, batch, wave, result,
   parser, or optimizer fields.
4. Keep the configured raw root explicit and use a fresh run ID. The runner
   records flat per-coordinate evidence, even when it schedules workers in
   parallel. Run one design's campaign with
   `codify spectre campaign CELL [--run-id ID] [--manifest FILE] [--coordinates FILE]`
   (defaults `designs/CELL/spectre_manifest.json`, `coordinate_examples.json`,
   and run ID `CELL-spectre-<UTC with nanoseconds>`); `--plan` validates both
   files and the fresh run root offline. Task Python calls
   `codify_virtuoso.cadence.standalone_spectre_runner.run_campaign` directly.
5. Use `W` for concurrent workers and `B` for coordinates per worker per wave.
   The default is `W=4`, `B=16`, giving a wave capacity of 64 and at most four
   simultaneous Spectre processes.

Read [the campaign and coordinate grammar](references/standalone-spectre-manifests.md)
before writing either JSON file. Use `maestro-manifest-workflow` for saved-view
readback authority. After raw evidence exists, use
`spectre-psf-parser-spec-workflow` to author a task-owned extraction spec and
run the matching provenance-bound parser.

For a first standalone campaign on a PDK, or after changing PDK releases or
stacks, read [PDK runtime discovery](references/pdk-runtime-discovery.md)
before the first DUT execution. The project must own a sourceable runtime
C-shell fragment; the runner sources it after the base Cadence C-shell setup.

For a retained failed standalone campaign, read [failed-run triage]
(references/failed-run-triage.md). Diagnose the exact child run before changing
the runtime contract or scheduling another fresh run.
