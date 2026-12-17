---
name: agentic-design-team
description: Tune a circuit with a small team of agents instead of a black-box optimizer - an arbiter sets the trade-off, a strategist picks a few variables and narrow steps, a proposer writes and runs designs with a stated reason each, a judge verifies and diagnoses - in short rounds on deck-level simulations, with a ledger, hard limits the agents cannot edit, and the user owning ranges, topology and OA.
---

# Agentic Design Team

Use this skill when a design must be moved toward several specs at once, the
physics is partly understood, simulations are expensive, and the useful
region is narrow: re-tuning after a substitution (layout parasitics, a new
device), closing a stability margin, trading gain against power near hard
limits. Each design is a deliberate, explained move from a measured parent,
not a sample from a wide box.

It does not own the evaluator. Designs are simulated as deck-level case runs
(`deck-experiment-workflow`) and read through the consuming project's metric
contract; an agent may call an engine optimizer for a sub-question, but the
engine never drives. Use a plain optimizer instead when the space is cheap,
smooth and the physics unknown.

## Before round 1 (the coordinator, with the user)

1. **Envelope**: list every variable with its range, step and current value,
   which are free, which are frozen (and by what: a layout, a decision), the
   hard limits and the soft objectives. The user confirms it. It is written to
   the task's design-space file; no agent edits it.
2. **Evaluator**: one source deck by explicit identity and hash; settle the
   numerical settings that can flip a verdict (e.g. an SP pivoting tolerance)
   and whether a recheck changes feasibility, before any search.
3. **Reproduction gate (round 0)**: re-run the starting design(s) and match
   the known values. Then a calibration round: one-variable steps from the
   start give a measured sensitivity table (lever, corrector, inert, hazard).
4. **Brief**: write `agents/common.md` - the binding rules below, the hard
   limits, the frozen variables and the priors learned so far.

## The round

| Step | Agent | Writes |
| --- | --- | --- |
| 1 | arbiter | `rounds/rNN/direction.md`: stage, ranked soft priorities with targets, what to protect |
| 2 | strategist | `rounds/rNN/plan.md`: free variables (few), held ones, sub-ranges and steps, method, design count, HB extras |
| 3 | proposer | `rounds/rNN/proposals.json` (each design with a `why`), cheap tests first, expensive tests only for designs that pass, `results.md` |
| 4 | judge | `rounds/rNN/feedback.md`: results real?, near-miss diagnosis (binding limit, likely variable, by how much), sensitivities |
| 5 | coordinator | `log.md`, ledger refresh, report to the user |

Explorer and mechanism analyst join only when the parametric moves stall;
verification takes finalists to OA. Role prompts: [roles](references/roles.md).
Files and identities: [task layout](references/task-layout.md).

## Binding rules

- Hard limits and the envelope are fixed for the agents. A range change is a
  "Range request" (with what the technology or layout allows and the
  concern) that the coordinator takes to the user. Topology changes start only
  after the parametric search has shown its limit, each with its expected
  mechanism, and go to the user before any new OA view.
- One lever per design near a constraint boundary, plus at most its
  corrector, from a measured parent. Combine only what was measured at that
  parent.
- Predict before running: each design states its expected values; the error
  history decides between exploring and exploiting.
- Tiered evaluation: cheap tests (DC, SP) for all, the expensive one (HB)
  only for the designs that pass plus a few the strategist justifies.
- Every run is evidence: new run identity per round, never rerun into an
  existing one, failures kept and reported.
- Progress without combining objectives: the best of each objective at fixed
  levels of the others, plus the extremes; always the full front.
- Account the cost per round (designs, simulator time, agent time) so the
  method can be compared with an engine at an equal budget.

## Evidence

Two runs on a distributed amplifier (deck level): at an equal evaluation
budget the team reached more swing at the power cap than NSGA-II from the same
seeds, and found feasible designs at lower power than any feasible NSGA-II
point; a second run moved a drooping start to the robust target in a few
rounds. What worked and what went wrong: [lessons](references/lessons.md).

Read `core/codify-core` for storage, provenance and failure policy, and
`simulation/deck-experiment-workflow` for the evaluator, before round 0.
