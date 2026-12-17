# Task layout and identities

The design lives in the consuming project's `designs/<CELL>/` as vdraw data
(`circuit.json`, `layout.json`, generator parameters), tracked in git. The
task folder holds only the envelope, the agents and the round notes - no
scripts.

```
<task>/
  README.md          goal, hard targets, current parent commit, results by round
  envelope.json      user-approved envelope (agents never edit it)
  agents/
    common.md        binding rules, hard targets, frozen items, adopted checks
    analyst.md strategist.md proposer.md judge.md
  rounds/rNN/
    diagnosis.md plan.md proposal.md result.md verdict.md
  ledger.md          one row per round (below)
  lessons.md         lesson -> check -> status
  log.md             coordinator log and user decisions
```

## envelope.json

```json
{
  "kind": "agentic_layout_envelope_v1",
  "note": "who approved what, when (append, never rewrite)",
  "cell": "<CELL>",
  "reference": {"deck": "<path>", "sha256": "<hash>"},
  "hard_targets": {"<metric>": ">= <value>", "<cost>": "<= <value>"},
  "frozen": {"circuit_values": "<frozen deck id>", "topology": "<schematic view>", "temperature_C": 27},
  "movable": ["placement", "routing", "generator:<block>.width", "generator:<block>.turns"],
  "fixed_interfaces": {"pins": "...", "line_pitch_um": "...",
                       "symmetry": {"axis": "x=0", "exceptions": ["N line taps"]}}
}
```

## ledger.md

| Round | Parent commit | Commit | Change | Predicted | Measured | Verdict |
| --- | --- | --- | --- | --- | --- | --- |

## lessons.md

| # | Trigger -> symptom | Cause | Check (where it runs) | Replay on defect commit | Status |
| --- | --- | --- | --- | --- | --- |

## Identities

- A round is identified by `rNN` and its commit. The accepted commit is the
  next round's parent; the README names the current parent.
- Raw folders are referenced by run id and path; their `manifest.json` names
  the commit. A rerun gets a new id with the reason in `log.md`.
- Fixed signoff/extraction folders may be replaced; the manifest hash then
  marks older references stale.
