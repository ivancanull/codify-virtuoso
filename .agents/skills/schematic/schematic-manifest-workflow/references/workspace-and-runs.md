# Workspace And Runs

Resolve every path from the explicit project TOML. The configured workspace
root owns tracked configuration; the standalone design project owns immutable
manifests and compact evidence; the configured external run root owns raw run
artifacts.

```text
<workspace-root>/config/project.toml           the one workspace descriptor (codify workspace init)
<project>/manifests/develop/                   current unapproved revisions
<project>/manifests/archive/                   superseded immutable revisions
<project>/manifests/examples/<task>/           approved immutable examples
<project>/functional_tests/manifest_debug/     preserved manifest-error corpus
<project>/evidence/<operation>/<run-id>/       compact immutable evidence
<configured-runs.root>/<run-id>/               raw per-run artifacts
```

Do not create `private/`, `evidence/`, or `manifests/` as generic scaffolding.
The Bridge env remains private; the tracked TOML contains explicit identities
and paths but never credentials.

## Start A Workflow

Use `workspace-bootstrap` (`codify workspace init`) for the initial authorised
configuration. Before a live operation, run `codify workspace check` and use the
verified Bridge session created by the command.

Create a PDK inventory only when an explicit capture is required. It is an
immutable input, not an implicit per-run scan. Allocate a unique run identity
before generating or applying a manifest; it records the inventory hash and
the run-scoped cell index. Read selected master interfaces into that run, then
use an approved compact catalog for subsequent manifest decisions.

Every run records one explicit library/cell/view identity and an explicit
terminal state. Never use `latest`, GUI focus, modification time, or glob order
to select an input or evidence artifact.
