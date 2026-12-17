---
name: schematic-manifest-workflow
description: Author, validate, render, inspect, or diagnose deterministic netlist and schematic manifests with explicit OA and evidence identities.
---

# Schematic Manifest Workflow

Choose the reference that matches the operation, then follow only that path:

| Operation | Required reference |
| --- | --- |
| Workspace configuration, inventory, or run allocation | [Workspace and runs](references/workspace-and-runs.md) |
| Natural-language proposal, netlist manifest, or schematic placement | [Manifest authoring](references/manifest-authoring.md) and [catalog usage](references/catalog-usage.md) |
| Render a new target or inspect a saved OA view | [Render and readback](references/render-and-readback.md) |
| Diagnose a renderer, manifest, OA, or netlist failure | [Failure classification](references/failure-classification.md) |

## Operating Rules

1. Use the configured project TOML for all PDK, OA, design, run, inventory,
   registry, and Bridge paths. Never add a machine-specific path to this skill.
2. Use only approved catalog interfaces for devices, terminals, and parameters.
   Keep missing design facts in `assumptions` or `unresolved`; do not guess.
3. Create immutable manifest revisions and fresh OA/evidence identities. Never
   overwrite a manifest, saved OA target, capture, raw run, or evidence record.
4. Invoke live Cadence only through the versioned command named by the selected
   reference. Do not use ad hoc Bridge, CIW, or filesystem operations.
5. Require saved-OA topology, port-net bindings, parameter agreement,
   zero-warning Cadence checks, and netlist connectivity before accepting a
   render. Screenshots are outside this workflow.
