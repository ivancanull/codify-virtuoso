# Reconstruct from an OA-Only Library

## Principle

Treat the received OA library and historical results as immutable evidence.
Reconstruction succeeds through semantic readback and reproducible exports,
not by copying OA files into Git or guessing from screenshots.

## Workflow

1. Establish home, OA, new-run, legacy-result, bridge, and protected-model
   roots without changing them.
2. Inventory library/cell/view identities, technology binding, permissions,
   symlinks, and external dependencies.
3. Build a dependency graph from instances and configuration bindings.
4. Identify top-level designs, reusable leaf cells, testbenches, Maestro views,
   and unresolved masters.
5. Read semantic interfaces headlessly: pins, terminals, instances,
   connectivity, parameters, hierarchy, view types, and relevant geometry.
6. Recover Maestro intent: design/config selection, tests, analyses, sweeps,
   corners, temperature, variables, models, saves, outputs, and expressions.
7. Cross-check recovered setup against actual legacy netlists and logs. Mark
   each fact as observed, derived, inferred, user-confirmed, or unresolved.
8. Create design directories in dependency order, starting with leaf cells.
9. Write deterministic design-owned read/create/check and experiment scripts.
10. Export and validate one representative deck before any new simulation.
11. Reproduce one minimal experiment into a fresh run root, then expand scope.
12. Publish a coverage report; do not hide unresolved or unverifiable cells.

## Required Evidence

- OA library identity and receipt fingerprint;
- cell/view inventory and dependency graph;
- semantic snapshots and schematic/symbol consistency;
- external library, model, Verilog-A, and file dependencies;
- Maestro setup identity and recovered configuration;
- exported deck, tool version, and hash;
- simulator invocation, raw-result identity, and extraction version;
- comparisons to independent historical results with declared tolerances.

## Success Criteria

A reconstructed scope is complete only when a clean scripted invocation can
recreate its semantic design state or export, the exported deck agrees with
independent OA readback, results bind to one exact manifest, and historical
comparisons either pass or retain an evidence-backed discrepancy. Similar
waveform appearance alone is not reproduction.
