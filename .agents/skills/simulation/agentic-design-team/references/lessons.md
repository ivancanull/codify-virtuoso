# Diagnostic checks for candidate comparisons

Choose checks that address the observed discrepancy. Record the parent
design, the cases compared and the evidence that supports each decision.

| Observation | What to inspect | Decision |
| --- | --- | --- |
| The baseline moved | Compare source and rendered hashes, model selection, analysis settings, loading and readout definitions. | Resolve the differences before using the baseline for a design comparison. |
| A variable has no effect | Inspect the edited statement and its binding in the active hierarchy. | Distinguish an unused variable from a weak circuit sensitivity. |
| A candidate barely passes | Quantify the margin relative to measurement precision and solver sensitivity. | Flag uncertainty or use a targeted recheck if authorized. |
| A sweep ends early | Check completion, the requested grid and the actual point inventory. | Report the measured range and leave missing values unknown. |
| Two changes interact | Compare each change separately and together against the same parent. | Revise the model if the joint effect differs from the prediction. |
| A candidate reaches a bound | Check the allowed range, quantization and the direction of local improvement. | Report the active constraint. Keep proposals inside the approved bounds. |

For comparisons between search methods, record the same starting conditions,
evaluation budget, feasibility criteria and stopping rules. Limit performance
claims to reproducible measurements.
