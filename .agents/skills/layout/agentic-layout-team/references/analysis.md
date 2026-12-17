# Comparing layout candidates

## Identify the data

Start with the parent and candidate commits. Match each layout to its hash,
build readback, signoff result, extraction records and simulator inputs.
Read the recorded paths and hashes in `chain.json` and the individual run
manifests. A stale or missing artifact limits the conclusions available.

## Check comparability

- Check the solver's completion evidence, warnings and actual sample coverage.
- Verify port order, reference conductors, units, frequency grids, bias,
  load and model settings. Match measurement definitions across runs.
- For EMX, compare the Touchstone data with the declared port map.
  `codify_virtuoso.analysis.readers.read_emx` reads a retained EMX run.
- For an extracted hierarchy, inspect how subcircuits and terminal names
  map to the reference. Check that each modeled device and interconnect
  appears once.
- Choose validity checks appropriate to the circuit. For example, compare
  matched branches only where the design expects symmetry.

## Test a proposed cause

Compare the observed change against the predicted effect and the project
limits. Inspect the affected block's local response alongside the system
measurement. If further evaluation is authorized, use a controlled deck
substitution to isolate the changed block. Hold other settings constant and
record the exact edits and the new run identity.

For coupled changes, compare each change separately and together when the
decision depends on their interaction. Report alternative explanations that
the comparisons cannot exclude.

## Present the result

Show the parent and candidate values with units, conditions and uncertainty.
Use overlays when they clarify the measurement. Include conflicting evidence,
missing cases and the smallest useful follow-up check.
