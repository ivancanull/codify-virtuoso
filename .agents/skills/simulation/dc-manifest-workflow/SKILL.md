---
name: dc-manifest-workflow
description: Author and validate manifest-owned DC operating-point and bias-characterization experiments with explicit raw outputs and saved-OA evidence.
---

# DC Manifest Workflow

Use this skill to author a DC operating-point or bias-characterization
experiment. It describes manifest creation and validation; it does not
authorize changes to an existing OA cell or Maestro view.

1. Read the DUT/testbench schematic authority and record the explicit library,
   cell, view, terminal bindings, bias variables, and DC reference planes.
2. Use `schematic-manifest-workflow` to author or validate the fixture, then
   create a `maestro_multi_analysis_manifest` with one `dc_op` test.
3. Declare the shared variables, temperature, `dc` analysis with
   `saveOppoint: true`, and the exact raw nets and terminal currents needed for
   bias verification. Every raw output needs `name`, `output_type`, and
   `signal_name`.
4. Validate offline before applying. After a saved view changes, use its
   immutable Maestro readback and matching `setup_sha256` for export or run.

Read [DC manifest contract](references/dc-manifest.md) while authoring. Read
`codify-core` for provenance rules and `maestro-manifest-workflow` for the
apply, readback, export, and execution lifecycle.
