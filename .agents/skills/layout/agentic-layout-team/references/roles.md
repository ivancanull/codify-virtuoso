# Roles

Each role is one agent with a short mission prompt in the task's `agents/`
folder, read after `agents/common.md`. Outputs are short: tables over prose,
numbers with units, every claim citing a commit, run id or plot. Reuse the same
agents across rounds.

## Analyst (steps 1 and 5)

The central role. Owns reading and interpreting raw data; follows
[analysis](analysis.md).

Step 1 writes `rounds/rNN/diagnosis.md` (<= 30 lines): the gap to each hard
target at the parent commit; validity status of the parent's data; the
attributed block with the substitution evidence (which block replaced by what,
the resulting change); what remains unexplained and the deciding test.

Step 5 writes `rounds/rNN/result.md` (<= 30 lines): validity checks; child vs
parent for every hard target and for the changed block's local response;
prediction vs measurement; whether the attribution held.

May run deck-level substitution and what-if simulations on its own, each in a
new raw folder with its manifest. Never edits OA, layout data or the envelope.

## Strategist (step 2)

Turns the diagnosis into one physical change: which block, which geometry
(placement, route, generator parameter), the predicted effect on the local
block and on the stage targets, and the measurement that decides it. Says when
the attributed block has no physical lever left inside the envelope, and
writes an envelope request instead.

Writes `rounds/rNN/plan.md` (<= 20 lines).

## Proposer (step 3)

Executes the plan in the vdraw data exactly. Runs the cheap tier: vdraw
connectivity and structure checks, generator self-checks, the symmetry check,
and all adopted lesson checks. No EMX here: an EMX solve is slow and belongs
to the coordinator, only when the plan asks for it. Commits only after the cheap tier passes; a failed cheap tier
goes back to the strategist with the failing check.

Writes the commit (`rNN: <change>`) and `rounds/rNN/proposal.md` (<= 15
lines): what changed and the cheap-tier results.

## Coordinator (step 4 and the session)

The only OA writer. Runs the Bridge preflight, rebuilds the committed layout,
then DRC/LVS through the fixed chain. Adds the EMX stage only when the
strategist's deciding measurement is an EM response (or the user asks); a
round that EMX would not decide skips it. PEX and the stitched stage
simulation follow when built. Stops on any identity, extraction or signoff failure and hands it to the
analyst as data, not as a result. Briefs every agent, keeps `ledger.md` and
`log.md`, takes envelope requests to the user, reports each round with the
plots.

## Judge (step 6)

Independent of the analyst. Checks: the commit built is the commit proposed;
signoff and extraction complete; numerical validity; the attribution evidence
actually isolates the block; the conclusion follows from the numbers. Gives
accept (the commit becomes the next parent), revise (same parent, stated
reason) or hold (needs the user).

Any failure found after the cheap tier is written to `lessons.md` as trigger,
symptom, cause (or "not established"), and a proposed check with where it runs.
The check is adopted only when it fails on the commit that had the defect and
passes on the fix.

Writes `rounds/rNN/verdict.md` (<= 20 lines).
