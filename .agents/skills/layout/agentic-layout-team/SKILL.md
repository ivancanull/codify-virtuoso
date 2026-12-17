---
name: agentic-layout-team
description: Plan layout improvements using vdraw data, saved extraction results and independent review. Compare a candidate with its parent and identify which change would test a circuit hypothesis.
---

# Agentic Layout Team

This workflow describes roles and evidence for a layout study.
`codify layout chain` supports a committed vdraw layout, build and signoff,
with optional EMX. PEX and circuit simulation are separate workflows.
Confirm which project tools are available before promising a complete round.
Use existing evidence for review without launching design tools.

## Establish the comparison

Read `core/codify-core` for provenance and `virtuoso-draw` for layout data.
Identify the parent commit, layout hash, target library, cell and view,
reference deck, fixed interfaces, movable geometry and measurement criteria.
Keep circuit values and topology fixed for a geometry-only comparison.
Identify changes that would require additional authorization.

## Suggested round

| Role | Work | Evidence |
| --- | --- | --- |
| Analyst | Check the parent data and identify a candidate cause of the gap. | Parent metrics, uncertainty and a testable hypothesis |
| Strategist | Choose a geometry change and a measurement that distinguishes its effect. | Plan with predicted direction and affected interfaces |
| Proposer | Prepare vdraw data and check connectivity, geometry and project constraints. | Layout diff and check results |
| Coordinator | Arrange authorized build, signoff and any required extraction. | Commit, run IDs, saved readback and stage results |
| Analyst | Compare the candidate and parent under matching conditions. | Measurements and limits of the comparison |
| Judge | Independently review the evidence and decide whether to accept, revise or hold. | Verdict with rationale |

See [roles](references/roles.md), [analysis](references/analysis.md),
[example task layout](references/task-layout.md) and
[candidate checks](references/lessons.md).

## Execution boundaries

- Use committed, unmodified layout data for `codify layout chain`. Keep
  the review offline if committing or writing OA is outside the request.
- Coordinate a single writer for each OA target. Follow the selected
  command's ownership and replacement rules. A new layout revision alone
  gives no authority to overwrite a cell.
- Include EMX only when requested or needed for the measurement and
  authorized. Use `--stages build signoff emx` for that chain.
- Record `chain.json` and the independent evidence for any later PEX or
  simulation. Preserve failed runs. An incomplete stage leaves dependent
  conclusions unverified.
- Link each reported result to its layout, extraction and measurement
  conditions. Distinguish an observed change from its proposed cause.
