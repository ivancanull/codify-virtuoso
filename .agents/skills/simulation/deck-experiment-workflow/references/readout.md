# Readout

Two layers, deliberately separate: Codify reads raw files without meaning;
the consuming project computes its contract values with its own parsers.

## Generic readout (Codify)

```bash
codify deck read <run id> --output <task>/curated/<name>_readout.json \
  --dc-test dc_op --oppoint-test dc_op --instances DUT.X1.Q1 --fields ic vce betadc --sweep-test hb_diff
```

- status per case and test, and each test's `raw_psf`;
- `dc_scalars`: every finite real scalar of `dcOp.dc` by raw key (node
  voltages, source terminal currents such as `VDD:p`);
- `operating_points`: named fields (`ic`, `vce`, `betadc`, `gm`, `ft`, ...) of
  named device instances from the per-instance STRUCT file `dcOpInfo.info`.
  Instance names are the simulator's hierarchical names as the file writes
  them; a missing instance or field is an error;
- `sweep_points`: which indexed sweep files (`sweephb-NNN_...`) exist and how
  many are contiguous from index 0.

The output file must not exist; a readout is evidence of what was read.

## Contract values (consuming project)

A case manifest has the coordinate-manifest shape, so the project's
extraction and parser layers read a deck case exactly as they read an
optimizer coordinate: materialize the contract's inline specs once under
`<run>/inputs/specs`, run or reuse each declared extraction under
`<case>/extractions/<name>/` with its own manifest, then parse the values. A
consuming project typically exposes this as one call, for example
`deck_values.run_values(contract, run_root, cli_path=...)` with the contract
loaded from its `metrics.json` and parser module.

Rules the readout follows:

- **Partial cases.** When a declared test is missing or failed, the values
  whose extraction needs it are `None` and the case lists the test under
  `missing`. Nothing is filled from another run.
- **Retained specs.** A run keeps the specs it was first read with; reading it
  with a different contract is refused. Use a new run or a copy for a
  different contract.
- **Guards.** The contract's frequency-grid guards apply. An experiment that
  changes the SP grid on purpose reads with guards off and says so.
- **HB longest valid prefix.** A power sweep that stopped converging leaves a
  gap or a last point that is not antiphase. Read the longest prefix
  contiguous from step 0 that the reader accepts (link the first N sweep files
  into a temporary folder with `deck_readout.prefix_links`, reduce the spec's
  point count to N, retry on the reader's rejection of a later step). Report
  the last converged drive and the compression reached; a swing at a
  compression point beyond the prefix is a lower bound, printed with `>`.
- **Per-run sweep step.** A figure or table over a power sweep uses that run's
  own start and step from its analysis statement, never a step assumed from
  another run.
- **`pivrel` first-point artifact.** With `pivrel=1e-3` an S-parameter sweep
  can carry an artifact at its first point that moves with the sweep start.
  Tie-break a stability verdict with a second run at `pivrel=0.1` or a
  different start before reporting it; keep the testbench value in the record.
- **Op-point identity.** Compare operating points by instance name at the same
  corner and temperature, and say which stage was read.
