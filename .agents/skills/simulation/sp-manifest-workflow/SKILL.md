---
name: sp-manifest-workflow
description: Author and validate manifest-owned two-port S-parameter experiments with explicit P1/P2 order, reference impedance, and Touchstone evidence contracts.
---

# SP Manifest Workflow

Use this skill to author a two-port S-parameter experiment. The current Codify
result exporter supports exactly two ports and a Touchstone `.s2p` result; it
does not define an N-port workflow.

1. Record the explicit P1/P2 fixture order, each port reference plane, positive
   `Z0`, DC blocks/chokes, bias network, and all fixture elements that affect
   the reported S-parameters.
2. Use `schematic-manifest-workflow` for the port fixture. Author exactly one
   `dc_op` test and one `sp_two_port` test in the Maestro manifest.
3. Declare the SP frequency grid and point outputs for `S11`, `S21`, `S12`,
   and `S22`; preserve the P1/P2 order and `Z0` in provenance.
4. Validate offline, then require saved OA/Maestro readback and an L3 deck
   audit before L4 execution or `.s2p` extraction.

Read [two-port SP manifest contract](references/sp-manifest.md) while
authoring. `maestro-manifest-workflow` owns execution and
`export_saved_maestro_results.py` owns the current two-port result export.
