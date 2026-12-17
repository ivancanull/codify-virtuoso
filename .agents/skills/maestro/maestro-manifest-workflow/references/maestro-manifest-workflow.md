# Maestro Manifest Workflow

This is the canonical Maestro workflow contract for an installed Codify
workspace.

## Contract

`maestro_multi_analysis_manifest` declares one schematic identity, one new
Maestro view, variables, named tests, analyses, raw outputs, and provenance.
Each raw signal has all `maeAddOutput` fields:

```json
{"name":"/VBIAS/PLUS","output_type":"terminal","signal_name":"/VBIAS/PLUS"}
```

Temperature is a simulator option. Task code derives metrics from raw saved
data, never from substituted calculator expressions.

After a user edits the saved Maestro view, the creation manifest is historical
provenance only. Run `codify maestro read CELL` to create an immutable
readback artifact from the explicit OA view. It carries a normalized setup and
`setup_sha256`; later L3/L4 operations must reread the named view and reject a
hash mismatch before trusting settings.

| Command | Level | Contract |
| --- | --- | --- |
| `codify maestro validate CELL [--manifest FILE]` | Offline | Validates one supported manifest without Cadence. |
| `codify maestro create CELL [--manifest FILE]` | L2 | Creates, saves, and reads back a new manifest-owned view; does not run. `--overwrite` reads the view back, deletes it, creates it and reads it back again; `--extend-existing`, `--sync-analysis-test TEST`, `--sync-variables` update an existing view in one declared way. |
| `codify maestro read CELL [--manifest FILE] [--view VIEW]` | L2 | Captures one explicit saved Maestro view into an immutable normalized readback manifest; does not modify it. |
| `sync_saved_maestro_parametric_sweeps.py` | L2 | Updates only declared saved job sweeps. |
| `codify maestro sync-corners CELL [--manifest FILE]` | L2 | Creates or updates the manifest-declared PVT corners (temperature list and model-section overrides) of an existing saved view in place and verifies them by readback, between a fresh L2 readback before and after (`maestro-CELL[-VIEW]-{pre-corners,corners,post-corners}-UTC`, one UTC); never removes a corner. |
| `codify maestro sync-switch-view-list CELL [--manifest FILE]` | L2 | Updates only the manifest-declared switch view list of an existing saved view (run ID `maestro-CELL[-VIEW]-switch-view-list-UTC`). |
| `codify maestro apply-point CELL SOURCE_DECK [--run]` | L2 (L4 with `--run`) | Writes a change of variable values only into an existing saved view in place, after checking every manifest variable by value against the deck the point was simulated from; verifies the saved values in a fresh readback. With `--run`, runs the saved setup, closes the session it opened, and copies that history's PSF to PSF-ASCII under the raw run root (`[maestro] psf_bin`). |
| `load_maestro_coordinate.py --coordinates <set> --coordinate-id <id>` | L2 | Loads one coordinate of a `spectre_coordinate_set_v1` document into the saved view at global and test scope and verifies it; saves unless `--no-save`; `--open-gui` leaves it open on screen for inspection. Does not run. |
| `export_batch_spectre_scs.py [--test <name>]` | L3 | Uses a creation manifest only before manual edits; afterwards use `--readback-manifest`, which is rechecked against OA before export. |
| `run_maestro_coordinate.py --set NAME=VALUE` | L4 | Temporarily applies one coordinate, captures explicit history, restores it, and uses `save=False`. |
| `codify maestro run CELL [--manifest FILE]` | L4 | Takes a fresh L2 readback, keeps a copy in the design's evidence, and rechecks it before running the saved setup exactly as read. |
| `codify maestro convert-history CELL HISTORY [--view VIEW] [--all]` | L4 postprocess | Copies one explicit history (never `latest`) to PSF-ASCII under the run root; reader files only unless `--all`. No session needed. |
| `render_ocean_from_maestro_manifest.py`, `run_ocean_script.py` | Standalone L4 | Produces/runs one script from a declared test and verified L3 deck; never edits Maestro. |
| `export_saved_maestro_results.py` | L4 postprocess | Exports DC CSV plus two-port SP `.s2p` from the run record of `run_maestro_coordinate.py`, `codify maestro run` or `codify maestro apply-point` (every test must bind one history); does not interpret pass/fail. |

Repeat `--set NAME=VALUE` only to form one explicit temporary coordinate for
all enabled saved tests. Use manifest `parametric_sweep` for saved
`start`/`step`/`stop` sweep setup instead.

## Design Points, Sessions, And Replacement

A change of variable values only (a design point from a search) is applied in
place with `codify maestro apply-point`. Replacing the view
(`codify maestro create --overwrite`) is for a change of tests, analyses, outputs, or
schematic identity, and it discards the view's run history.

An open Maestro session holds the files of its view. Deleting a held view
removes only what the session does not hold and leaves an empty, unreadable
view, so the view delete (`codify view delete`, and the delete step of every `--overwrite`) refuses any view that a Maestro session holds, and
`codify maestro apply-point` refuses a Maestro window on its view (background
sessions are closed only with `--close-background-sessions`).
`codify maestro run` leaves the window it opened for inspection; that window
then holds the view until it is closed. Callers that must not leave a session
behind use `run_saved_maestro(..., close_opened_session=True)`, as
`codify maestro apply-point --run` does.

## PVT Corners

A manifest may declare `corners`, each with a `name`, a `temperatures` list and
`models` (model file and section overriding the test defaults), for example
`{"name": "slow", "temperatures": ["0", "27", "125"], "models":
[{"file": "$SPECTRE_MODEL_PATH/<model library>.scs", "section":
"ss"}]}`. Maestro expands each temperature into its own
point. The built-in `Nominal` corner is never declared; it keeps the tests' own
models and temperature and stays the corner that deck export uses, so
optimization exports are unchanged by PVT corners.

The readback records `corner_details` only when PVT corners exist, so the
`setup_sha256` of a Nominal-only view is unchanged. A run records every point
under `points` with the model sections and temperature read from that point's
own netlist; `codify maestro apply-point --run` copies a multi-point history as
`<point>/<test>/psf`. Bind a result to its point by those recorded conditions,
never by point number alone.

## RF And Evidence

DC bias, AC voltage transfer, two-excitation AC/Y extraction, and port-based
SP are different experiments. Y extraction needs matching coordinate, model,
current-sign, and frequency-grid evidence; true SP uses a separate port
fixture. Fixture port impedance/order, DC blocks, RF chokes, DC bias, and
Touchstone `Z0` define the reported reference plane, not intrinsic DUT match.

Do not use `latest`, GUI focus, or modification time as an identity. Saved OA
readback, connectivity checks, and the L3 deck audit are the required evidence
for this workflow.

Keep creation manifests and every readback artifact immutable. A project may
designate one current readback for a view, but never overwrite previous run
evidence. If the saved setup cannot be represented by the supported readback
export contract, stop rather than use stale creation-manifest settings.
