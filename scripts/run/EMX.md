# Structured EMX extraction

For AI selection of a fitted device type, first read
[EMX_DEVICE_SELECTION.md](EMX_DEVICE_SELECTION.md). The native choice catalog is
`codify_virtuoso.cadence.emx_catalog`: `DEVICE_TYPES`, `get_device_type`, and
`validate_device_ports`. It uses the previously inspected EMX 2024.1 definitions,
not a runtime inventory or a PDK device list.

The typed functions in `cadence/emx_model.py` accept native `device_type` and
ordered ports as kwargs, derive the ModelGen mapping, and reject unknown types,
port-count mismatches, and N-port fitting. `fit_emx_model` takes completed
Touchstone data and an explicit fitting band in Hz. `generate_emx_model_views`
adds native view creation with a project-verified Bridge client. Neither function
uses layout-qualified names for the active simulation view: it is always
`schematic_sim`, with `symbol` as the default interface. The manifest records the
selected physical layout and extraction. Existing targets are still refused;
this does not authorize overwriting a model or the cell's existing symbol.
Neither function
performs extraction; neither claims electrical fit verification. Native creation
was exercised with EMX 2024.1 on one two-port single-ended inductor, including
named schematic/symbol readback. Other device families remain unqualified.
Native callbacks run through a SKILL++ `.ils` wrapper; optional overwrite state
is guarded when the session has not initialized it.

`run_emx.py --input /absolute/path/experiment.json` runs an already-exported GDS
structure. Add `--dry-run` to inspect the argument array without running EMX.
Use the shared Python environment selected by the owning design project.

The runner has no device-type or two-port restriction. Inductors, transformers,
capacitors, transmission lines, and coupled routing use the same input contract:

- `schema`: `codify-emx-run/1`.
- `oa_identity`: provenance-only library/cell/view array; OA is not accessed.
- `executable`, `process_file`, `cadence_cshrc`: explicit site-owned paths.
- `gds_file`, `gds_sha256`, `gds_cell`: exported geometry and its integrity gate.
- `raw_run`: explicit output directory, which must not exist.
- `ports`: ordered objects with `id`, GDS `pin`, and boolean `reference`.
  Each produces `-p id=pin`; reference ports additionally produce `-x id`.
  This reproduces EMX port-exclusion syntax; the process and connectivity must
  still establish the intended electrical reference.
- `sweep_Hz`: positive `start`, `stop`, `step`, with start less than stop.
- `solver_options`: EMX argument array for mesh, dimensional treatment,
  encrypted-process access, and other solver-specific settings. Each array
  item is one argument, without shell quoting.

The runner retains the exact input, GDS, command, implementation hash, solver
log, message log, Touchstone output, and completion manifest in `raw_run`.
It sources the declared Cadence csh setup and executes the solver locally.
Existing output directories are rejected, preserving successful and failed runs.

This command does not export OA, select GUI presets, qualify port connectivity,
or extract device-specific figures of merit. Solver version and warnings are
retained in `solver.log`. Port review, mesh convergence, model suitability, and
device-specific interpretation remain explicit experimental gates.
