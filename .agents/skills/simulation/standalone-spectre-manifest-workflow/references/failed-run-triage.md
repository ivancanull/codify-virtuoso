# Retained Standalone Failure Triage

Work from one explicit retained run directory. Do not retry while triaging and
do not overwrite its raw evidence.

1. Read the parent `manifest.json`, affected coordinate `manifest.json`, and
   the exact command, runtime fragment path/hash, source/rendered deck hashes,
   `spectre.out`, stdout, stderr, and raw-file inventory.
2. Compare source and rendered decks only for the declared coordinate
   replacements. Compare the failed runtime contract with a compatible known
   success: base Cadence shell, PDK fragment hash, PDK release/stack, model
   paths, simulator executable/version, and ADE/AHDL context.
3. Classify the earliest demonstrated failure as executable/environment,
   PDK/model read-in, deck rendering, analysis/convergence, or missing result.
   Preserve `unclassified` when the retained evidence cannot establish one.
4. For `SFE-74`, stop at protected-block read-in. Preserve the logs and compare
   the full runtime contract; do not assume one missing variable and do not
   automatically retry. A runtime configuration correction always receives a
   fresh run identity.
5. Keep parser work separate. A parser may inspect a completed, explicitly
   named child manifest and its required raw files; it must not turn partial or
   failed raw output into a successful electrical result.
