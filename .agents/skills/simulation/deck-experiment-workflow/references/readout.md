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

## Project measurements

The project defines the measurement, stimulus, normalization, sampling
window and acceptance criteria. Record these alongside the source run and
the analysis code used to compute the result.

- Match operating points by instance and operating condition. For sweep
  comparisons, use the actual grid of each run.
- Report missing or failed tests explicitly. Use a fresh output path when
  re-reading a run with a different measurement definition.
- For an incomplete sweep, `deck_readout.sweep_points` lists the available
  points. `deck_readout.prefix_links` can expose a contiguous prefix from
  index zero in a new directory for a compatible reader. Verify the samples
  before using them and report the coverage. A file inventory alone cannot
  establish convergence or a metric outside that range.
- If an observation depends on a numerical setting, record the setting and
  label the uncertainty. A controlled comparison can assess sensitivity
  when additional runs are authorized.
