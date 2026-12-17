# Storage Layout

## Principle

Separate human-editable project material, Cadence-native design state, and
generated run evidence. A path is classified by its purpose and resolved
target, not by its filename.

## Project Root

Keep these under home storage:

```text
<project-root>/
  AGENTS.md
  project.yaml
  designs/
  scripts/
  specs/
  snapshots/
  docs/

<agent-skill-root>/                     reusable Codex skills
<bridge-runtime-root>/                  bridge source and virtual environment
<bridge-private-root>/                  bridge configuration and credentials
```

This domain owns source code, tests, compact semantic OA readbacks,
specifications, screenshots, notebooks, reports, and migration inventories.
Do not store OA databases or new raw simulator output here.

Each new design or reconstruction receives its own direct child under the
configured projects root, normally named for its logical library. Do not nest
new projects under a reusable workflow repository's `research/` directory;
that directory may describe an existing historical corpus but is not a
project-creation convention.

The shown project tree is an ownership map, not an initialization template.
Create only files and source directories needed for the immediate task. In
particular, do not pre-create `private/`, `evidence/`, or `manifests/`:
`private/` is created only by authorized bootstrap for local secrets or Bridge state, `evidence/` is
allocated by an explicit capture or run, and `manifests/` exists only after a
manifest workflow is chosen.

## Cadence Context Root

Every child must belong to a named Cadence design context:

```text
<cadence-context-root>/
  <technology-or-program>/
    <oa-library>/
    <oa-library>_runs/
    cds.lib                 optional Cadence-native support file
    .cadence/               optional declared tool runtime root
    virtuoso_start.log      optional declared runtime file
```

The OA and run roots must be distinct siblings. The design context may contain
Cadence-native files required to resolve, open, netlist, simulate, verify, or
export those designs. Avoid generic top-level buckets such as `tmp`, `misc`,
`downloads`, `scripts`, `screenshots`, or `archive`.

Allowed content:

- OA libraries, cellviews, library metadata, and tool-managed locks;
- Cadence-native configuration required by the declared design context;
- individually declared Cadence launchers, preferences, logs, and temporary
  state required when the technology directory is also the working directory;
- immutable run bundles with decks, logs, raw data, processed results, and
  manifests tied to a design;
- generated design deliverables tied to a declared cell/view or run.

Forbidden content:

- editable Python/SKILL repositories, tests, Codex skills, or virtualenvs;
- specifications, meeting notes, ordinary documentation, or screenshots;
- browser downloads, installers, unrelated archives, and personal backups;
- generic temporary folders or symlinks used to hide unrelated home content;
- copied protected PDK model contents.

Installed PDK and model files may live in separately governed design-kit roots.
Reference their canonical paths and hashes; do not copy them into an OA library,
run bundle, project, or skill.

## Project-Specific Paths

Keep exact technology, library, cell, model, and run facts in the project's
`AGENTS.md` and `project.yaml`. The reusable skill defines the pattern, not a
particular PDK layout.

## Audit Policy

Create a JSON policy for `scripts/check_storage_layout.py`:

```json
{
  "home_roots": ["/absolute/path/to/project-root"],
  "cadence_root": "/absolute/path/to/cadence-context-root",
  "design_contexts": [
    {
      "oa_library": "/absolute/path/to/oa-library",
      "runs_root": "/absolute/path/to/external-run-root"
    }
  ],
  "cadence_support_files": [
    "/absolute/path/to/cadence-context/cds.lib",
    "/absolute/path/to/cadence-context/start_virtuoso.csh"
  ],
  "cadence_support_symlinks": [
    {
      "path": "/absolute/path/to/cadence-context/.cdsinit",
      "target": "/absolute/path/to/approved-technology-setup/.cdsinit"
    }
  ],
  "cadence_runtime_roots": [
    "/absolute/path/to/cadence-context/.cadence",
    "/absolute/path/to/cadence-context/.tmp_user",
    "/absolute/path/to/cadence-context/logs_user"
  ],
  "cadence_runtime_files": [
    "/absolute/path/to/cadence-context/virtuoso_start.log"
  ]
}
```

Run:

```bash
python scripts/check_storage_layout.py storage-policy.json
```

The checker treats declared OA, run, and runtime roots as opaque bundles.
Support symlinks are allowed only when both their path and exact resolved
target are declared. Runtime roots and files must be listed individually;
declaring one does not permit generic sibling `tmp`, `logs`, `misc`, or
`scripts` paths. The checker reports unclaimed paths but never moves or deletes
anything.

## Safe Remediation

1. Check for active Virtuoso and simulator processes.
2. Record a read-only inventory with paths, types, owners, sizes, timestamps,
   symlink targets, and hashes where practical.
3. Classify each unclaimed item as allowed, misplaced, or ambiguous.
4. Select a destination under home storage for misplaced editable material.
5. Copy and hash-compare before requesting approval to relocate the original.
6. Use Cadence-aware procedures for OA or tool-managed bundles.
7. Re-run the inventory. Deletion is a separate retention decision.
