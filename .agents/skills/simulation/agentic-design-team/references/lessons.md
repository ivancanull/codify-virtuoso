# Lessons from two runs

Both on a differential distributed amplifier, deck level, nominal
temperature. Run 1: swing at a power cap, one agent authoring candidates for
an engine evaluator. Run 2: gain and power with the full team of this skill.

## What worked

- **A reproduction gate first.** Round 0 re-evaluated known designs; it
  caught an evaluator setting (SP pivoting 1e-3) that failed a stable design.
- **Written predictions.** Every refuted prediction became a physical finding
  (follower starvation, an optimum moving with headroom). The error history
  told when to explore and when to exploit.
- **A judge separate from the proposer.** In run 2 it caught three readout
  defects: pivoting spikes in either SP table, variables with no effect on the
  instantiated circuit, and a table mismatch in one metric.
- **Tiered evaluation.** Cheap tests for all, the expensive harmonic-balance
  test only for designs that passed: most of the time saved.
- **A lever with its corrector** (a gain lever paired with the resistor that
  restores the margin it costs) kept most of the gain while staying feasible.
- **Walking the front along the costly objective** (power) with exact power
  arithmetic, and transferring a lever found at one end to the others.
- **One contrarian design per round** (the opposite move or an unvisited
  corner) instead of random sampling; it found the best swing-per-mW
  direction in run 1.
- **A pinned bound treated as a result.** A variable sitting at its range
  edge means the space is limiting; widened only with the user's approval.

## What went wrong, and the rule it produced

- Stacking several good changes near a constraint boundary broke stability
  (1 of 12 feasible). -> One lever per design, plus at most its corrector,
  from a measured parent.
- The evaluator's pivoting tolerance rejected stable front designs. ->
  Settle numerical settings and the recheck policy before round 1.
- Setup failures cost attempts before any simulation. -> A one-design dry run
  of the evaluator before round 0.
- Out-of-grid and duplicate candidates cost re-authoring and evaluations. ->
  Check bounds and de-duplicate against the ledger while authoring.
- Model extrapolations (a swing proxy, a supply cost measured elsewhere) were
  wrong. -> Trust measured local sensitivities; re-measure a lever's cost in
  each new region.
- Rounds too small spend most time on overhead. -> 16-24 designs once trends
  are clear; 6-8 only for calibration or a single question.

## Comparison with an engine

At an equal evaluation budget from the same seeds, the agentic flow reached
higher swing than NSGA-II at the same power cap, and stayed feasible at lower
power than NSGA-II reached. The price is agent
time and tokens and a possible bias toward the agents' own model; NSGA-II at
a larger budget was not tested.
