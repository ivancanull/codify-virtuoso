# Provenance and Verification

## Contents

- [Run Layout](#run-layout)
- [Manifest Binding](#manifest-binding)
- [Concurrent Agent Handoff](#concurrent-agent-handoff)
- [Verification Levels](#verification-levels)
- [Failure Rules](#failure-rules)

## Run Layout

Store new runs outside the editable project and OA library:

```text
<runs-root>/
  <circuit>_<YYYYMMDDTHHMMSSZ>/
    manifest.json
    inputs/
    outputs/
    results/
    logs/
    snapshots/
```

Use the project's exact run layout when it declares one; the circuit plus UTC
timestamp form is the default. Allocate a fresh run directory before execution.
Do not add agent IDs, ports, sessions, or histories to the directory name unless
the project policy requires them. Record those identities in the manifest.

Direct Maestro and standalone Spectre outputs use distinct run IDs or distinct
declared execution subtrees. Never let one path overwrite the other.

Never select a run through `latest`, modification time, GUI focus, or an
unqualified Maestro history. Preserve failed runs and retry into a new run ID.

## Manifest Binding

Record, as applicable:

- project revision and dirty state;
- design, library, cell, view, and experiment identities;
- owning agent plus the verified Virtuoso PID, owner, start time, cwd, parent
  process chain, DISPLAY, verified VNC server/listener and viewer route when
  GUI access was used, bridge profile/client ID and ports, setup path, and
  Cadence log path for live OA or Maestro operations;
- semantic OA snapshot identity;
- Maestro setup and history mapping;
- actual exported deck and hash;
- model paths, sections, and hashes without protected contents;
- geometry, bias, temperature, corner, sweep, and analysis settings;
- simulator executable, version, command, host, timestamps, and exit status;
- raw-result inventory and hashes;
- processing code identity and output hashes;
- qualification, coverage, limitations, and failure status.

Extraction must accept an explicit manifest and raw-result path. Reject stale,
ambiguous, or path-escaping references.

Do not record bridge credentials or a full process environment. A process tuple
records operational identity, not secrets. Revalidate it before later live work;
a PID from a completed shell, tool session, or agent turn is only historical
evidence.

## Concurrent Agent Handoff

Follow the required `virtuoso` skill's multi-session coordination rules for
process ownership, bridge isolation, and the single-writer gate. This reference
adds the project-evidence contract:

1. Allocate one explicit run directory using project policy.
2. Bind the exact OA identity, Maestro session/test/history, exported deck,
   simulator invocation, and processing code in its manifest.
3. Give another agent the manifest and immutable paths/hashes, not a focused
   window, assumed live process, `latest` alias, or shared output directory.
4. Require the receiving agent to revalidate any live process/session tuple
   before OA or Maestro work.
5. Keep one writer per cellview or Maestro setup. Parallelize offline tests,
   immutable-result processing, and explicitly read-only inspection instead.

Do not silently repoint a shared bridge env, reuse another agent's Cadence log,
break its OA lock, stop all CIW bridge daemons, or retry into its run directory.

## Verification Levels

### L0: Placement

Check file ownership, directory boundaries, exact-copy hashes, and preserved
legacy paths. Do not import or execute moved code unless requested.

### L1: Offline

Run imports, unit tests, parsers, manifest checks, and deterministic data
processing using fixtures or existing immutable bundles.

### L2: OA Readback

Use explicit headless library/cell/view operations. Compare interfaces,
instances, parameters, connectivity, hierarchy, and view inventory.

### L3: Export

Validate the actual Virtuoso-exported deck against OA readback, setup, models,
temperature, geometry, and analyses before standalone simulation.

### L4: Execution

Run Maestro or Spectre into a fresh path. Check completion, expected signals,
sweep dimensions, units, logs, and raw-result inventory.

### L5: Reproduction

Compare independently generated evidence to a historical or received baseline.
Declare tolerances and separate provenance disagreement from numerical
disagreement.

## Failure Rules

Treat disagreement among OA readback, Maestro setup, exported netlist, raw
results, and metadata as a provenance failure. Preserve failed runs that expose
model, license, convergence, binding, or methodology requirements. Never rank
or recommend an operating point unless the project explicitly authorizes that
scientific decision.

Also fail provenance when a run cannot be tied to one verified writer/session
or when two agents' artifacts were combined without explicit immutable
bindings.
