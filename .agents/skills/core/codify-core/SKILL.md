---
name: codify-core
description: Apply the shared Codify storage, ownership, provenance, verification, and failure-preservation rules across Virtuoso workflows.
---

# Codify Core

Read this skill before performing a routed Codify workflow. It supplies the
cross-cutting policy; domain skills supply the operation-specific contract.

## Core Rules

- Keep editable project material, Cadence-native state, and generated evidence
  in their distinct declared roots. Read [storage layout](references/storage-layout.md)
  before creating paths or auditing storage.
- Place single-design code with its design; move code to shared ownership only
  after actual cross-design reuse. Read [script ownership](references/script-ownership.md)
  before reorganizing automation.
- Bind every result to explicit OA, setup, deck, model, run, and processor
  identities. Read [provenance and verification](references/provenance-and-verification.md)
  before accepting evidence.
- Use the lowest verification level that addresses the request; a directory
  move is L0 and does not authorize OA work or simulation.
- Preserve active and failed work. Stop on a boundary, identity, or evidence
  mismatch rather than inferring state from GUI focus, `latest`, or timestamps.

## Select A Core Procedure

- For extending an existing project, read
  [extend-existing-project.md](references/extend-existing-project.md).
- For recovering an OA-only library, read
  [reconstruct-from-oa.md](references/reconstruct-from-oa.md).
- For an explicitly authorized replacement of a manifest-owned schematic,
  read [schematic-modification.md](references/schematic-modification.md).

Use [scripts/check_storage_layout.py](scripts/check_storage_layout.py) only
with an explicit storage policy. It reports unclaimed paths and never moves or
deletes them.
