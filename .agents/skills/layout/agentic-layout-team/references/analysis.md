# Analysis

The analyst reads raw data where it was written and decides, with evidence,
which block causes a gap. There is no fixed list of summary values: the analyst
chooses what to compute for the question, and states for each value how it was
computed (ports, band, method) so another agent can repeat it.

## 1. Find the data

Start from the round's commit. Every raw folder carries a `manifest.json`
*(planned writer)*: the commit, the built layout hash, the extraction views,
the deck and its hash, the analyses. Select data by that manifest, never by
folder name, "latest" or modification time. A manifest whose hash no longer
matches the current file means the folder was overwritten: stale.

## 2. Read

Use the shared readers *(planned)*: PSF (via conversion), Maestro history,
Touchstone with the EMX port map, Calibre netlists. Do not write a new parser in
the task. A missing reader is a request to the coordinator.

## 3. Validity before anything else

- Simulation completed; no non-convergence; required operating-point fields
  present and finite.
- SP files from EMX: passive, reciprocal, low-frequency points present (not
  extrapolated to DC), every port in the map.
- Stage: P/N symmetry where the layout is symmetric; SP vs HB consistent at
  small signal.
- Known traps: SP pivoting tolerance can create artefacts that depend on the
  sweep start; negative mu is not proof of oscillation; converged HB is not
  proof of stability; EMX port count is not the logical terminal count; PEX node
  names are renamed; replacing a wrapper must not duplicate its intrinsic
  device or keep its old collar RC.

A validity failure is reported as such. It is never attributed to layout.

## 4. Attribute

Never from one run. In order of cost:

1. **Child vs parent vs ideal** of the same deck: which target moved, by how
   much, and is the changed block's local response what the plan predicted?
2. **Local block response**: the block's SP or netlist against its budget or
   the frozen schematic value (for example band-mean loop L).
3. **Substitution in the stitched deck** (the analyst runs these itself):
   replace one block by its ideal value, by the parent's version, or short a
   suspected path, everything else unchanged. The block whose substitution
   closes the gap is the attributed block. Example of the pattern: shorting a suspected ground return and an emitter
   path separately and together located a tail-current loss.
4. **Independence**: before two changes are combined in one round, the
   substitutions of both blocks, separately and together, show the effects add.

If no substitution closes the gap, the result is "not established" with the
next deciding test.

## 5. Show

Plots from the actual data, parent and child overlaid: the stage Sdd 2x2 for
every SP run, the swing or compression curve for HB runs, and the one plot that
tests the round's question (for example the changed block's loop L vs
frequency against its budget). Contradicting curves are shown, not dropped.
