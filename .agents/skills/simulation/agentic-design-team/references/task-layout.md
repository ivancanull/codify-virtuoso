# Task layout and identities

This example uses synthetic values and project-defined JSON files.
Adapt the names and storage layout to the project's existing tools.
The deck runner accepts the generated cases file directly.

```
<task>/
  README.md            goal, hard limits, team, round protocol, results by stage
  design_space.json    agreed design space and constraints
  agents/
    common.md          binding rules, hard limits, frozen variables, priors
    arbiter.md strategist.md proposer.md judge.md ...   one mission prompt per role
  tools/
    propose_to_cases   proposals.json -> the evaluator's cases files
    read_round         run results -> rounds/rNN/results.{json,md} and the ledger
  rounds/rNN/
    direction.md plan.md proposals.json cases.json cases_hb.json
    results.json results.md feedback.md run.out
  ledger.json ledger.md  every design ever evaluated, feasible front first
  log.md               the coordinator's round log and user decisions
```

## design_space.json

```json
{
  "kind": "agentic_design_space_v1",
  "note": "who approved what, when (append, never rewrite)",
  "genes": {
    "R1_ohm":   {"min": 1.0, "max": 10.0, "resolution": 0.5, "deck": "R1"},
    "L1_pH":    {"min": 10, "max": 50, "resolution": 5, "deck": "L1"},
    "R2_ohm":   {"min": 0, "max": 100, "resolution": 10, "deck": "R2", "default": 50}
  },
  "frozen": {"W1_um": {"value": 1.0, "by": "layout version of cell X"}}
}
```

In this example, the project converter rounds to `resolution` and uses
the default deck value for an omitted optional variable. Record the resolved
values and keep frozen variables unchanged.

## proposals.json

```json
{"round": 3, "designs": [
  {"id": "r03_a1", "parent": "r02_g07",
   "genes": {"R1_ohm": 4.5, "L1_pH": 25},
   "why": "L1 +5 pH lifts the upper band; R1 +0.5 corrects the gain loss",
   "predict": {"dc_gain_db": 15.0, "min_mu_cc": 1.1}}
]}
```

## Identities

- Give each design a unique ID, for example `rNN_<letter><n>`.
- Run ids per round and test tier, e.g. `<task-slug>-rNN-default` and
  `<task-slug>-rNNhb-default`. A repeated run gets a new id (`rNNb`) and a
  reason in `log.md`.
- The ledger is rebuilt from the round results. A changed readout re-reads
  old rounds without simulation and says so in `log.md`.
- A finalist taken to OA gets its OA identity and the saved-versus-deck
  check recorded next to its ledger id.
