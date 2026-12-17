# Roles

The coordinator shares the objective, constraints, budget and current ledger.
Use the project's existing records or the [example task layout](task-layout.md).
Keep the judge independent of the proposals under review.

## Objective arbiter

Rank the objectives for this round, name any margins to protect and state the
condition for changing priorities. Cite the designs that motivate the choice.

## Strategist

Select the free variables, ranges and resolution within the approved limits.
Choose a method such as sensitivity measurements, a small grid or an optimizer.
Estimate the evaluation cost and identify which tests distinguish candidates.
Record the plan and any unresolved constraint.

## Proposer and simulator

Write the candidate values, parent IDs and rationale. Map proposals to the
project's cases and check that edits affect the intended variables. Run only
authorized tests. Record a fresh ID for each run and retain failures, timeouts
and skipped tests alongside the feasible candidates.

## Judge

Verify the input and run identities, solver completion, measurement coverage
and hard limits. Compare results with the predictions. For each near miss,
state the limiting specification and evidence for the suspected cause.
Separate verified effects from hypotheses and suggest a discriminating check.

## Explorer

When the search stalls, inspect the relevant operating points, margins or
other saved data. Identify a plausible mechanism and propose a focused check.
Flag any change that would require expanding the agreed scope.

## Mechanism analyst

Connect the proposed mechanism to a measurable prediction. Document the
assumptions, model or derivation, and the measurements that could confirm
or refute it.

## Verification

Apply the project's robustness checks to the selected candidates. If OA work
is authorized, confirm the target identity and compare saved design evidence
with the evaluated deck. Preserve protected references.

## Toolsmith

Maintain proposal conversion and readout tools. Check changes against
representative retained cases or synthetic fixtures. Explain intended
differences and investigate any unexpected ones.

## Coordinator

Resolve routine choices within the existing authorization. Keep the ledger
current, report material trade-offs and bring out-of-scope decisions to the
user before proceeding.
