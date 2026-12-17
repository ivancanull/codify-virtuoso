---
name: agentic-layout-team
description: Improve a physical layout against its extracted (PEX + EMX) circuit response with a small team of agents in short rounds - an analyst attributes the gap to a block from raw data and deck-level substitution tests, a strategist picks one physical change with a predicted effect, a proposer edits the vdraw layout data and commits it, the coordinator builds, signs off, extracts and simulates through fixed commands, and an independent judge accepts or holds; every lesson becomes an executable pre-check.
---

# Agentic Layout Team

> **Status: DRAFT for review (2026-11-18).** Items marked *(planned)* do not
> exist yet: vdraw generators and lesson checks, and the chain's `pex` and `sim`
> stages. Built: `codify layout chain` (build -> DRC/LVS, EMX only when named, of a committed
> layout, one folder and `chain.json` per commit) and the shared readers and
> calculation library (`codify_virtuoso.analysis`). Do not run this skill until
> the rest is built.

Use this skill when a layout must be moved toward a circuit target and the
response depends on measured parasitics: a gain cell or stage after its first
build, an interconnect that costs bandwidth, a ground return that breaks common
mode. Circuit values are frozen; only geometry moves. Each change is a
deliberate, explained move from a measured parent layout, not a sweep.

It is the physical sibling of `simulation/agentic-design-team` (same rounds,
separate judge, predictions, ledger, user-owned envelope). The differences: the
design is vdraw layout data in git, evaluation is a serial OA chain, and the hard
part is **analysis** - finding out from raw data which block causes the gap.

## Before round 1 (the coordinator, with the user)

1. **Envelope** (`envelope.json`, the user confirms it, agents never edit it):
   frozen circuit values and topology; hard targets; what may move (placement,
   routing, generator parameters, per cell); keep-outs and fixed interfaces
   (pins, line pitch, P/N symmetry axis and its declared exceptions).
2. **Reference**: one frozen deck by identity and hash. Any second reference
   (OA ideal, Maestro) is reconciled against it once, with the difference
   reported, before round 1.
3. **Round 0 (reproduction)**: rebuild the current layout from its git commit,
   run the full chain, and match the last known values. A mismatch stops the
   loop until it is explained.
4. **Brief**: `agents/common.md` - binding rules below, hard targets, frozen
   items, the lessons and checks adopted so far.

## The round

| Step | Agent | Does | Writes |
| --- | --- | --- | --- |
| 1 | analyst | Read the parent's raw data; attribute the gap to target to a block (compare with parent and ideal; deck-level substitution tests, run by itself) | `rounds/rNN/diagnosis.md` |
| 2 | strategist | One physical change aimed at the attributed block, with the predicted effect and the deciding measurement | `rounds/rNN/plan.md` |
| 3 | proposer | Edit vdraw data; cheap tier: vdraw checks, generator and lesson checks (no EMX); commit | git commit `rNN: <change>`, `rounds/rNN/proposal.md` |
| 4 | coordinator | Sole OA writer: build and DRC/LVS through `codify layout chain`; EMX (`--stages build signoff emx`) only when the plan's deciding measurement is an EM response; PEX and stitched stage simulation *(planned)* | raw folders, each with `manifest.json` |
| 5 | analyst | Numerical validity first, then child vs parent: did the prediction hold, and why or why not | `rounds/rNN/result.md` |
| 6 | judge | Independent review of steps 1-5: accept / revise / hold; late-caught failures become lessons with a proposed check | `rounds/rNN/verdict.md`, `lessons.md` |

Then the coordinator updates `ledger.md` and `log.md` and reports to the user.
Role prompts: [roles](references/roles.md). Analysis method:
[analysis](references/analysis.md). Files and identities:
[task layout](references/task-layout.md). Seed lessons:
[lessons](references/lessons.md).

## Binding rules

- **The envelope is fixed for the agents.** A change to it (a value, a
  topology, a pin, a keep-out) is a request the coordinator takes to the user.
- **One physical change per round.** Exception: changes to separate blocks may
  be combined when the analyst's substitution tests at the same parent showed
  their effects are independent; the plan cites those tests.
- **Predict before building.** Each change states its expected effect with
  sign and size; the error history decides how far to trust the next one.
- **Tiered evaluation.** Nothing is built in OA before the cheap tier passes.
  A late failure that a cheap check could have caught is a lesson.
- **Version = git commit.** Every change is a commit of the vdraw data; OA is
  rebuilt from it in place (no `_V2` cells). A named OA version exists only for
  alternatives that must coexist in OA for comparison.
- **OA has one writer** (the coordinator), serially. The analyst runs
  deck-level simulations only, each in a new raw folder, never in OA.
- **Raw data stays where Cadence, Calibre or EMX wrote it.** The task keeps
  pointers (run ids, paths), not copies. Every failure is evidence.
- **Numerical validity before attribution; never conclude from one run.**
  Unexplained stays "not established", with the deciding test named.
- **Analyst and judge are different agents.** No agent accepts its own work.
- **A lesson is adopted only as an executable check** (vdraw, generator or
  chain) that catches the original failure when replayed on its commit.

Read `core/codify-core` for storage, provenance and failure policy and
`virtuoso-draw` for the layout data, before round 0.
