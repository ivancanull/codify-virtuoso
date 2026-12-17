# Running

## Command

```bash
codify deck run tasks/<TASK>/<cases>.json <experiment>-<what>-default \
  [--workers 16] [--timeout 7200] [--replace] [--plan]
```

The run root is `<raw run root from project.toml>/<run id>`. The runtime
comes from the project: the Cadence C-shell file named by the environment
variable `spectre.cadence_cshrc_env` (exported by the project's Bridge
environment file, which the CLI loads), the PDK runtime fragment
`spectre.pdk_runtime_csh`, the model root and the BEOL stack. Spectre is
invoked exactly as the coordinate campaign invokes it (`csh -fc "source
<cshrc>; source <pdk csh>; exec spectre input.scs +escchars +log ... -format
psfascii -raw ..."`), one process per job, in a new session so a terminal
signal cannot reach a running job. No Bridge session or Virtuoso window is
needed.

## Layout and manifests

```
<run root>/
  manifest.json                 deck_experiment_run_v1: source decks + SHA-256, runtime, workers, timeout,
                                per case: edits, parameters, test status
  <case>/manifest.json          deck_experiment_case_v1: the coordinate-manifest shape
                                (tests.<test>.status, raw_psf, rendered deck + SHA-256, wall time, logs)
  <case>/<test>/netlist/input.scs    the deck that ran
  <case>/<test>/logs/spectre.out     plus stdout.txt, stderr.txt
  <case>/<test>/raw/psf/             the PSF-ASCII results
  <case>/<test>/record.json          the execution record, written as soon as the job ends
```

The run manifest is written with status `running` before the first job and
rewritten `completed` or `simulation_failed` at the end, so a crash leaves a
readable record. A case is `completed` only when all its tests are.

## Identity rules

- A run root that already exists is refused. Pass `--replace` only for the
  experiment's one replaceable default run (its fixed `...-default` id); then
  replace its curated results together with it. Any other run is immutable,
  including failed ones.
- A failed or timed-out test is a result: its logs stay and the case is
  reported `simulation_failed`. Diagnose from `logs/spectre.out`; never retry
  into the same folder.
- Record the processing code: the CLI records its own path and SHA-256 in the
  run manifest; a task script that calls the Python API passes
  `processing_code=Path(__file__)`.

## Workers and timeouts

Each job is one Spectre process. Sixteen workers suit a DC + SP matrix (a few
minutes per job); HB at a slow corner can run for an hour or more and needs
`--timeout` sized for it. A slow-corner HB sweep that stops converging at high
drive is normal: use a finer step on a shorter sweep for that corner (edit the
analysis statement) and read the longest valid prefix (see readout).

## Python API

```python
from codify_virtuoso.cadence.deck_edit import apply_edits
from codify_virtuoso.cadence.deck_runner import run_cases, runtime_from_config
from codify_virtuoso.config import load_project_config

config = load_project_config(Path("config/project.toml"))
runtime = runtime_from_config(config)          # after the Bridge env file is loaded
cases = {name: {"edits": edits, "parameters": resolved, "decks": {test: apply_edits(source[test], edits) for test in tests}}}
manifest = run_cases(run_root=config.raw_run_root / run_id, source=identity, cases=cases, runtime=runtime,
                     required_raw_files={"dc_op": ["dcOp.dc"], "sp_4port": ["sp.sp"]},
                     workers=16, timeout_s=7200, replace=False, processing_code=Path(__file__))
```

Use the API when the cases are computed (a search, a grid from a formula);
use the CLI when they are declared.
