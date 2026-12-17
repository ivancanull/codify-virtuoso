# Extend an Existing Project

## Workflow

1. Read project instructions and machine-readable paths.
2. Check active processes before touching scripts, OA, or run roots.
3. Identify the owning design, OA cell/views, experiment, and current evidence.
4. Capture the minimum pre-change evidence required by the selected
   verification level.
5. Classify the change as design operation, Maestro setup, SCS export,
   standalone Spectre, direct Maestro execution, or result processing.
6. Place the code with the owning design. Leave mixed or cross-design code in
   shared `scripts/` until its boundary is proven.
7. Execute only the changed stage and its prerequisites.
8. Store new outputs in a fresh external run ID. Never reuse an active or
   historical run directory.
9. Compare evidence at the selected level and record limitations.

## Stage Contracts

- **Design**: explicit library/cell/view identity; headless create/read/check;
  semantic snapshot, never copied OA files.
- **Maestro**: design binding, tests, analyses, variables, corners, models,
  saves, outputs, and result location.
- **Export**: actual Virtuoso-generated deck plus export identity and hash.
- **Standalone Spectre**: validated exact deck, referenced model hashes,
  simulator command/version, logs, and raw output.
- **Direct Maestro**: exact setup/history identity, per-test run mapping, logs,
  and raw output.
- **Processing**: explicit manifest and raw inputs; deterministic products;
  no discovery by `latest` or modification time.

## Active Legacy Runs

Do not move, rename, edit, or reseal files owned by an active process. Build new
parallel entry points if necessary. Migrate legacy runs only as a separately
approved operation after producers stop.

## Completion

Report changed ownership, executed verification level, evidence produced,
unresolved discrepancies, and legacy paths still retained. Do not claim a
scientific qualification from a code-placement or smoke-run task.
