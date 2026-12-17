---
name: agentic-design-team
description: Coordinate short rounds of circuit tuning with an arbiter, strategist, proposer and independent judge. Use for competing objectives, expensive simulations or a limited design space.
---

# Agentic Design Team

Use the team when joint decisions about several variables and objectives
benefit from independent review. A single sweep or a known calibration can
use the project's evaluator directly.

## Establish the task

1. Identify the hard limits, objectives, free variables, bounds, resolutions
   and frozen design choices. Use the existing project specification.
   Resolve any ambiguity that affects the proposed changes.
2. Record the parent design, source decks and hashes, metric definitions,
   numerical settings and evaluation budget. Read `core/codify-core` for
   provenance and `simulation/deck-experiment-workflow` for deck evaluation.
3. Check whether retained results can serve as a baseline. Compare inputs,
   conditions and measurement definitions. When reproduction is needed
   and authorized, record a new run and investigate material differences
   before attributing them to design changes.
4. Share the constraints and evidence with the team. The project supplies
   the evaluator, including any mapping from proposals to deck cases.

## Run a round

| Role | Decision or output |
| --- | --- |
| Arbiter | Rank objectives and state which margins to protect. |
| Strategist | Choose variables, candidate count, method and test coverage within budget. |
| Proposer | Record each candidate's parent, values, rationale and expected effect. Evaluate authorized cases. |
| Judge | Check source identities, measurement quality, feasibility and the evidence for each conclusion. |
| Coordinator | Update the ledger, report trade-offs and decide whether another round would help. |

Use the [role guidance](references/roles.md) and [example task layout](references/task-layout.md)
as needed. An explorer or mechanism analyst can investigate a stalled search.

## Decision boundaries

- Respect the authorized ranges, topology, OA scope and evaluation budget.
  Route changes outside that scope to the user. A deck experiment alone
  gives no permission to write OA.
- Choose a search strategy appropriate to the circuit. Isolated changes can
  help estimate sensitivity. Coupled moves may need a small joint sweep.
- Retain failed attempts and new run IDs. Label any skipped tests so that
  a cheap screening result cannot be mistaken for a fully evaluated design.
- Judge candidates against the agreed objectives. Include uncertainty,
  remaining checks and the cost of further evaluation.

See [diagnostic checks](references/lessons.md) for common causes of misleading
comparisons.
