# Task layout and identities

This example organizes project notes separately from the tracked vdraw
data. The project can use its existing layout and task records. The example
`envelope.json` describes the constraints for the team. It is not an input
to `codify layout chain`.

```
<task>/
  README.md          goal, hard targets, current parent commit, results by round
  envelope.json      agreed constraints and interfaces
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
  "frozen": {"circuit_values": "<frozen deck id>", "topology": "<schematic view>"},
  "movable": ["placement", "routing", "generator:<block>.width", "generator:<block>.turns"],
  "fixed_interfaces": {"pins": "...", "line_pitch_um": "...",
                       "symmetry": {"axis": "x=0", "exceptions": []}}
}
```

## ledger.md

| Round | Parent commit | Commit | Change | Predicted | Measured | Verdict |
| --- | --- | --- | --- | --- | --- | --- |

## lessons.md

| # | Trigger -> symptom | Cause | Check (where it runs) | Replay on defect commit | Status |
| --- | --- | --- | --- | --- | --- |

## Identities

- Keep each candidate's commit and parent commit alongside the comparison.
- Link the chain record and any separate tool manifests by path and run ID.
- Preserve earlier evidence. Recheck referenced hashes before reusing output
  from a path that may have changed.
