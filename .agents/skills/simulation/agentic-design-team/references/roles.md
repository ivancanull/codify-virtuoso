# Roles

Each role is one agent with a short mission prompt in the task's `agents/`
folder, read after `agents/common.md`. Keep outputs short (tables over prose,
numbers with units) and cite ledger design ids for every claim. Only the
proposer runs simulations; no agent touches OA except verification, and only
after the user approves.

## Objective arbiter

Decide the trade-off of the current stage among the soft objectives (for
example gain up, power down, margins to the hard limits, response shape),
given where the ledger stands. Do not propose designs or variables.

Writes `rounds/rNN/direction.md` (<= 15 lines): stage name; ranked soft
priorities with targets ("first reach any feasible design with X >= ...;
power secondary"); what to protect (margins kept above the hard limits); the
reason, citing ledger ids; when to move to the next stage.

## Strategist

Turn the direction into a plan: which variables to free and which to hold
(at which values), the sub-ranges and steps inside the envelope, the method
(one-variable sensitivity, small grid, Latin hypercube, or an engine optimizer
for a sub-question), the number of designs with the reason for the spend, and
which near-misses deserve the expensive test beyond the passers. Decide when
the parametric search has reached its limit and say so (the explorer joins).

Writes `rounds/rNN/plan.md` (<= 30 lines): method; free variables with
ranges and steps; held variables with values; design count and reason;
expensive-test policy; expected outcome; "Range request" if any.

## Proposer and simulator

Execute the plan exactly. Write `rounds/rNN/proposals.json` with every
variable of every design and a one-line `why` (and the predicted values),
convert it to the evaluator's cases, run the cheap tests for all, read, run
the expensive test for the passers and the plan's extras, read again. Run
long jobs in the background. Never rerun into an existing run identity (a new
one, with the reason, if a run must be repeated). A failed simulation is a
result: keep it, report it. Report counts, the feasible designs, the best
near-misses and any failure.

## Judge

Verify the round and give feedback. Check that the results are real (unread
or failed cases, numerical artefacts such as pivoting spikes, incomplete
sweeps, values that contradict the priors); diagnose each near-miss (binding
limit, the variable most likely responsible, by how much); estimate
sensitivities from the ledger; say plainly what worked and what did not.

Writes `rounds/rNN/feedback.md` (<= 30 lines): verified findings; diagnosis
table; directions (not exact designs) for the arbiter and strategist;
suspected artefacts; "Range request" if any.

## Explorer (joins after a stalled round)

Read one named design's operating point from its explicit raw run and
account for every mW and every volt of headroom per device. List the wasted
reserves; for each, propose one mechanism inside the block under study with
its expected sign and size, the limit it will hit, and a small test map
(<= 6 designs or exact deck edits). New elements and range changes are
flagged "needs user approval". Raw reading is allowed for this role only.

## Mechanism analyst

Before a new element is adopted: one circuit figure, the derivation (small
signal model with numbers), the operating-point values it uses, and one
fixture simulation that confirms the derived number. Explicit run ids and
source-deck hashes.

## Verification

Finalists only: the agreed robustness checks (corners, a denser expensive
test), then OA / Maestro and the saved-versus-deck agreement check when the
user approves. Never touch a frozen reference view; never create a versioned
copy of a cell.

## Toolsmith

Owns the task's tools and the design-space file, edited only after the user
approves a range or element. A new variable gets a deck edit that is a no-op
at its default. After any tool change, regenerate every old round's case
files and diff them byte for byte against the stored ones (the count must be
0).

## Coordinator (the main session)

Briefs every agent, settles routine conflicts, takes range requests and
topology proposals to the user, keeps `log.md`, refreshes the ledger, and
reports progress with the best candidates and plots every ~100 designs or
~1 hour, or when a hard limit looks unreachable.
