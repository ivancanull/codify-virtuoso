# Top-Level Parameter Audit

Use this procedure when an exported Spectre deck loads a PDK model library, or
when model read-in fails before analysis. It establishes the saved Maestro
parameter interface; it does not diagnose protected model internals by trial
and error.

1. Inspect the selected PDK's readable setup/model wrappers and release
   metadata for top-level parameters referenced by the chosen models. Also
   inspect a compatible successful deck only as evidence for values, not as a
   replacement for the current design contract. Never copy protected model
   content into the project.
2. Compare those controls with the explicit `variables` object in the Maestro
   creation manifest, its saved-view readback, and one exact L3 exported deck.
   The L3 deck's top-level `parameters` statement is the execution check.
3. Put a fixed PDK or model control in the manifest's top-level `variables`
   object when it must have the same value in every named test and coordinate.
   Keep the value as a compact Spectre token. Do not put it in the standalone
   runtime C-shell fragment, `runtime` object, test-local variables, or a
   coordinate manifest unless the experiment intentionally varies it.
4. Document the source of the value in manifest provenance or the design
   README: PDK release/stack, model-wrapper fact, compatible deck evidence,
   and any remaining uncertainty. Do not infer a value solely from an opaque
   `SFE-74` message.
5. A saved-setup change requires a fresh Maestro readback and L3 export. Check
   the exported parameter declaration before a fresh L4 Maestro or standalone
   run. Preserve prior failed raw evidence and never overwrite it.

Example shape only; the names and values are PDK- and stack-specific:

```json
"variables": {
  "VDD": "3.3",
  "model_control": "1"
}
```

Temperature remains a simulator option, not a top-level design variable.
