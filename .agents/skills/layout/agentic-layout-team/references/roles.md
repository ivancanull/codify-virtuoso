# Roles

Use the project's existing records or the [example task layout](task-layout.md).
Link each decision to a commit, saved result or run ID.

## Analyst

Use the [analysis guidance](analysis.md) to establish the gap to target,
check the parent data and propose a cause. Identify which measurement would
distinguish competing explanations. After evaluation, compare the candidate
with the parent and report whether the observations support the prediction.

## Strategist

Select changes within the agreed geometry and interface constraints.
Identify the affected block, expected effect, required checks and evaluation
cost. Flag any decision outside the current scope.

## Proposer

Prepare the vdraw edits and review the resulting diff. Check connectivity,
geometry and any project-specific invariants. Record failures and unresolved
questions. A chain evaluation requires a committed layout. Commit only when
authorized.

## Coordinator

Coordinate access to the OA target. Confirm the intended library, cell,
view and commit before any authorized build. Record build, signoff and any
requested extraction results separately. Stop dependent stages on failure
and preserve the run evidence.

## Judge

Review the proposal independently. Verify the commit and layout hash,
requested stage results, measurement validity and support for the proposed
cause. Record an acceptance, a revision request or an unresolved decision.
Suggest a repeatable check for defects that can be detected earlier.
