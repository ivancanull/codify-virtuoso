# Codify Virtuoso Workspace Rules

## Workspace layers

- Root-level `src/`, `scripts/`, `schemas/`, `tests/`, and `.agents/skills/`
  own versioned workflow implementation. Keep PDK selection and site paths as
  explicit inputs; do not move implementation code into a design subtree.
- `public/` contains shareable workflow guidance, empty templates, and offline
  fixtures. It must not contain real Bridge env files, site paths, credentials,
  OA, PDK content, or raw runs.
- A new design or reconstruction project belongs in a separate workspace
  chosen by the user. Its project root may own PDK-specific
  configuration, inputs, manifests, functional cases, catalogs, captures, and
  compact evidence when those work products are explicitly needed.
- `config/project.toml` (written by `codify workspace init`) is a design
  workspace's one tracked descriptor for explicit paths and identities; it must
  never contain credentials.
- `private/` is ignored local state for real Bridge env files, credentials,
  and transient output. It is user-created only when needed; never add its
  contents to Git.
- Use synthetic inputs for public tests, including mocks and examples. Keep
  tests tied to real PDKs, design names, measurements, paths and workflow
  history in the local design project. Review the files selected for publication.
- Document reusable tool behavior. Keep personal habits and design-specific
  heuristics out of mandatory steps. Planning and inspecting saved results
  should work without another simulation.
- Keep previews free of run output. Bound temporary data, avoid copying raw
  result trees per case and clean up only scratch files owned by the current
  invocation. Preserve active runs, failed runs and user evidence.

## Research-first scope

- This project's mission is to develop and evaluate a deterministic Virtuoso
  agent.  Manifests, renderers, readers, evidence records, and functional
  cases exist to improve that agent; they are not independent product
  frameworks.
- This repository combines reusable Codify workflow code with deterministic
  schematic-manifest research inputs, Cadence readback evidence, validation,
  and planning.
- Keep the current experiment narrow. Do not add LLM generation, OA writing,
  GUI automation, or generalized PDK support unless the active task requires
  it.
- Preserve raw readback evidence. Never silently replace a failed capture or
  overwrite an existing evidence JSON file.
- Treat installed PDKs as read-only. Do not copy protected model content or OA
  databases into this repository.

## Development failure taxonomy

Every failed experiment must be classified from evidence.  Use `unclassified`
while evidence is incomplete; the final diagnosis must distinguish these two
causes and must not infer one from the visible failure stage alone.

### Manifest-caused failures

A `manifest_error` means the renderer correctly executed its documented
contract, but the input manifest requested an invalid or unsupported design
fact.  Examples include an unknown master or terminal, wrong topology, a
dangling endpoint, an invalid placement, or a CDF parameter binding that the
selected PDK device does not preserve.

- Preserve these failures as long-lived evidence for a future manifest debug
  agent.  Never silently repair or replace the failing input, failed OA, raw
  renderer record, or saved-OA readback.
- Store immutable run evidence under the standalone project's unique
  `evidence/` directory and register the case in its
  `functional_tests/manifest_debug/cases.json` using explicit project-relative
  paths.
- A debug case must retain the exact input snapshot, explicit OA identity,
  failed gate, expected-versus-observed facts, compact saved-OA/netlist/log
  evidence, a separate diagnosis record, known uncertainty, minimum remedy,
  and the expected debug-agent classification.
- Use preserved successful bindings or topology facts as controls when they
  help isolate the offending manifest field.  Do not copy protected PDK
  callback or model content into the diagnosis.
- Reproduce a live case only with a derived manifest using a fresh target cell
  and a fresh evidence/raw-run identity.  Never overwrite the failed OA target.
- Fix the next experiment in a newly versioned manifest.  Keep the failing
  manifest in the debug corpus even after the corrected experiment passes.

### Implementation-caused failures

An `implementation_error` means the manifest remains a valid experimental
input but project code, a parser, a generated command, orchestration, or a
tool integration behaved incorrectly.  Interrupted processes and incomplete
evidence publication are implementation/execution failures unless evidence
also proves an independent manifest error.

- Preserve enough development evidence to reproduce and regression-test the
  script defect, but do not add it to the manifest debug-agent corpus and do
  not label the input manifest invalid.
- Correct the project implementation and add a focused offline or functional
  regression test at the closest owner.  Keep raw external output in the
  configured raw-run root and compact results in the project.
- If an implementation failure may already have created OA, preserve that OA
  and retry with a fresh target identity.  A script fix never authorizes
  overwriting the partially generated cell.

### Classification gate

- Compare the manifest, saved OA, independent tool output, and the documented
  tool contract before assigning a cause.  A netlist-export failure after a
  correct saved-OA readback is not automatically a manifest error.
- Record competing hypotheses and explicit uncertainty when the root cause is
  not yet demonstrated.  Keep the case `unclassified` rather than polluting
  either regression corpus.
- When both a manifest defect and a script defect are observed, create two
  linked diagnosis records and two distinct regression expectations instead
  of collapsing them into one label.

## Script-only Virtuoso operations

- All project Virtuoso, OA, CIW, schematic, netlist, and GUI operations must be
  invoked through versioned commands in `scripts/`.  Do not use ad hoc
  `virtuoso-bridge eval`, temporary `python -c`, or hand-entered CIW SKILL as
  part of an experiment.
- Keep each command thin: argument and config parsing, verified-session setup,
  one call into `src/codify_virtuoso/cadence/`, and evidence writing.
  Cadence APIs, SKILL builders, parsers, and diagnostic logic remain in
  `src/codify_virtuoso/cadence/`.
- A script must allocate its evidence and raw-run identity before the first
  state-changing operation and must publish an explicit terminal status.  A
  stale `running` record after interruption is itself an implementation defect
  to preserve and fix.

## Maestro Manifest Operations

- A standalone design project owns immutable schematic and Maestro manifest
  inputs under `designs/<DESIGN>/`; do not put implementation scripts in a
  newly manifest-owned design directory. Its `tasks/<TASK>/` package owns the
  experiment protocol, explicit task wrappers, coordinate rendering, and
  device-specific extraction. This repository owns reusable Maestro code only.
- Keep the generic implementation in
  `src/codify_virtuoso/cadence/maestro_*.py` and the matching thin CLI
  in `scripts/maestro/`. Do not add Bridge calls, SKILL strings, netlist
  parsing, or metric formulas to a task wrapper when the behavior is generic.
- `codify maestro create` creates one new manifest-owned
  Maestro view; `export_batch_spectre_scs.py` exports one independent audited
  deck per declared test; `codify maestro run` runs an already saved setup
  without editing it; and `export_saved_maestro_results.py` extracts an exact
  completed Maestro history. Use `export_batch_spectre_scs.py --test <name>`
  for focused L3 diagnosis; it is the same audited exporter used for batches.
- A multi-analysis manifest must declare every test, analysis, variable,
  corner, simulator option, raw output, and provenance fact. Each raw output
  must include the three `maeAddOutput` inputs: `name`, `output_type`, and
  `signal_name`. Do not replace missing raw signals with calculator outputs or
  infer them from GUI display state.
- Batch export proves only L3. A task may render a fresh standalone deck per
  explicit coordinate from a hash-verified exported source deck, but it must
  retain the source deck hash, rendered input hash, command, raw path, and
  terminal status. Direct Maestro and standalone Spectre remain sibling L4
  paths with separate run identities.

## Directory ownership

For new standalone projects, project-owned paths such as `config/`,
`catalog/`, `manifests/`, `functional_tests/`, `evidence/`, and `docs/` live
at the project root when their corresponding task needs them. They are not a
fixed initialization skeleton: do not create `private/`, `evidence/`, or
`manifests/` preemptively. The `codify-virtuoso` source repository owns only
automation code, skills, documentation, and tests; it does not own design
corpora.

| Path | Responsibility |
| --- | --- |
| `config/` | PDK-specific contracts such as expected Bridge profile and technology identity. They may reference an external Bridge `.env`, but never copy credentials, hosts, ports, or license configuration. |
| `src/codify_virtuoso/config.py` | Parse and validate the project TOML contract. |
| `src/codify_virtuoso/session.py` | Load the explicit Bridge env and prove the configured profile, read-only probe, and live-window gate before a Cadence operation. |
| `src/codify_virtuoso/cadence/` | The sole owner of project-specific SKILL string builders, SKILL response parsers, and read-only OA reader functions. |
| `scripts/` | Thin CLI orchestration only: parse arguments, load project config, obtain a verified session, call `src/` helpers, and write new evidence JSON. Scripts must not contain inline SKILL expressions, `execute_skill` calls, or SKILL output parsers. |
| `schemas/` | Strict versioned input contracts for manifests. |
| `catalog/` | Compact, approved device interface metadata derived from readback evidence; not a copy of a PDK library. |
| `manifests/develop/` | Generated, experimental, failing, or unapproved manifests used by explicit development tasks. |
| `manifests/archive/` | Immutable superseded development manifests. Preserve their filename and update explicit project references when archiving. |
| `manifests/examples/<task>/` | User-approved immutable schematic examples, grouped by research task. Never edit them in place; create a new revision. |
| `functional_tests/<task>/` | One independent research task with a concise README, explicit cases, and fixed expectations. Actual run output stays in the sibling `evidence/`. |
| `evidence/` | Unique, compact JSON evidence from actual readback and planning. Do not use `latest` as an experiment identity. |
| `tests/` | Offline unit tests for root implementation code, config/session policy, SKILL builders, parsers, and deterministic transformations. |
| `.agents/skills/<domain>/<skill>/` | Canonical active agent workflow guidance and focused procedural references. Domains are `core`, `workspace`, `schematic`, `simulation`, `maestro`, `technology`, `oa`, and `release`; do not add flat compatibility skills. |
| `docs/` | Optional project-owned reports and troubleshooting records; do not duplicate active reusable workflow contracts here. |
| `public/` | Shareable Bootstrap guidance, empty templates, and synthetic fixtures. |
| `private/` | Ignored credential-bearing Bridge env/profile state and transient local output. |

## Cadence and Bridge boundary

- Use `virtuoso-bridge-lite` only through `connect_verified()` for project
  tools. It must resolve the configured profile, return the configured probe
  result, and confirm the required live window before reading OA state.
- Use explicit library/cell/view identities. Do not rely on GUI focus,
  selected objects, modification time, or `latest` directories.
- Read-only tools may use only documented Bridge APIs and the SKILL builders
  in `src/codify_virtuoso/cadence/`. Before adding a SKILL call, check
  the installed Bridge references and a working example.
- Keep OA mutation APIs out of reader tools. A dedicated renderer may use them
  only with explicit `--apply`, a fresh target identity, and the full
  schematic-generation-quality validation gate.

## Manifest and functional-task workflow

- Put every new manifest in `manifests/develop/`. User-approved schematic
  examples belong in `manifests/examples/<task>/`.
- Treat every manifest revision as immutable. To change any design fact, copy
  it to a newly versioned development filename and allocate a fresh OA target
  and evidence identity before running.
- Before authoring a schematic placement, validate the netlist topology contract. Every
  top-level port/pin name must exactly equal its bound net name; reject a
  mismatch before placement or any Virtuoso operation.
- When a development revision has a successor in the same manifest series,
  move the superseded source into `manifests/archive/`. Preserve the
  exact filename, update every explicit functional-test and documentation
  reference to the archive path, and never rewrite its input snapshot or
  evidence record.
- Keep the newest unapproved revision in `manifests/develop/`. Do not
  archive a current candidate merely because it failed; first create its
  successor and retain the failed case in the manifest-debug corpus when
  applicable.
- Copy a development schematic manifest into
  `manifests/examples/<task>/` only
  after its current checks pass with zero schematic-check warnings and the
  user approves it. Copy the exact verified input; never modify an approved
  example in place. Later changes begin with a new development revision.
- Treat a manifest's file revision (for example `-v2.json`) and its
  structural `manifest_level` as separate facts. The only levels are
  `netlist` and `schematic`; evidence maturity is recorded only in evidence.
  Follow the `schematic-manifest-workflow` manifest-authoring reference; a
  revision number never proves a gate.
- Every newly authored manifest must declare `manifest_level`. Older
  untagged or v0-v4-tagged manifests retain their historical meaning until a
  new revision is authored; do not retrofit or overwrite evidence-bound inputs.
- When an experiment exposes a manifest defect or a suspected manifest defect,
  add a troubleshooting record using
  `docs/manifest-troubleshooting.md` before
  creating the successor manifest. Record the exact failing input/evidence,
  visible symptom, evidence-based root cause, classification and uncertainty,
  and the minimum next-experiment change. A confirmed `manifest_error` must
  also be registered in
  `functional_tests/manifest_debug/cases.json`.
- Give each functional research task its own directory under
  `functional_tests/`. Keep task inputs and evidence as explicit relative
  paths; do not discover them through `latest`, modification time, or glob
  order.

## Verification

- Install this repository and `virtuoso-bridge` as editable installs in one
  Python 3.12 virtual environment, then run `python -m pytest tests -v` from it.
- On a new machine, run `codify workspace check` (with `--workspace` or from
  inside the workspace) and resolve every failed check before the first Cadence
  operation.
- A live reader run must create a fresh, explicitly named JSON file in
  `evidence/` and retain its source library/cell/view plus
  connection evidence.
