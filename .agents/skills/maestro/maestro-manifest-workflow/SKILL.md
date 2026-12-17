---
name: maestro-manifest-workflow
description: Create, validate, read back, export, run, or extract a manifest-owned Cadence Maestro experiment with explicit setup and evidence identities.
---

# Maestro Manifest Workflow

Use this skill for a manifest-owned Maestro setup. Read
[maestro-manifest-workflow.md](references/maestro-manifest-workflow.md) before
creating, reading back, exporting, running, or extracting the experiment.

Read `codify-core` for shared storage and provenance policy, and use
`virtuoso` before any Maestro or Bridge operation. Keep creation manifests and
saved-view readbacks immutable. After a user changes a saved Maestro view, use
the explicit readback manifest and reject a changed `setup_sha256`; never
return to the historical creation manifest.

When a PDK model wrapper, exported-deck audit, or retained model read-in
failure identifies fixed top-level controls, read [top-level parameter
audit](references/top-level-parameters.md) before changing the manifest.

For a harmonic-balance test, use `hb-manifest-workflow` to author it before
bringing it here for execution. HB carries its own power sweep inside the
analysis options rather than as a parametric sweep, names its fundamental as a
design variable, and reaches the circuit only through a port's `vaDBm`, so none
of the `dc`/`ac`/`sp` patterns transfer unchanged.

Choose the lowest applicable level: offline validation, L2 apply/readback, L3
deck export, or L4 execution/extraction. Direct Maestro and standalone Spectre
are sibling execution paths and must retain separate raw-result identities.

## Executable Value Syntax

Use compact simulator tokens in executable manifest values. Valid examples are
`10f`, `30p`, `2u`, `1m`, `100M`, `0.9`, and `27`; invalid prose examples are
`10 fF`, `30 pH`, `2 um`, and `0.9 V`. The suffix is a compact simulator
scale token, and the value's physical dimension comes from its parameter or
analysis context. Keep human-readable units in README/provenance text, not in
the executable manifest values.
