# Task layout and identities

One task folder per search. The consuming project chooses where task folders
live; inside, the layout is fixed so any agent can find the round state.

```
<task>/
  README.md            goal, hard limits, team, round protocol, results by stage
  design_space.json    the user-approved envelope (agents never edit it)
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

Values are rounded to `resolution`; a gene with `default` is optional in a
proposal (the deck value is used). Frozen variables are listed with the
reason so nobody proposes them.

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

- Design ids `rNN_<letter><n>`, unique for the task; never reused.
- Run ids per round and test tier, e.g. `<task-slug>-rNN-default` and
  `<task-slug>-rNNhb-default`; a repeated run gets a new id (`rNNb`) and a
  reason in `log.md`.
- The ledger is rebuilt from the round results; a changed readout re-reads
  old rounds without simulation and says so in `log.md`.
- A finalist taken to OA gets its OA identity and the saved-versus-deck
  check recorded next to its ledger id.
