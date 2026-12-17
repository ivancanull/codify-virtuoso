---
name: ac-dual-manifest-workflow
description: Author and validate independent AC-DUAL schematic and Maestro manifests for two-port small-signal characterization, using explicit saved-OA evidence and reference-plane contracts.
---

# AC-DUAL Manifest Workflow

Use this skill when creating or reviewing a testbench that measures input and
output port admittance, resistance, or capacitance with independent AC
excitations. It is guidance and templates, not authorization to modify an
existing OA cell or Maestro view.

## Workflow

1. Read the explicit DUT/testbench schematic and symbol authority. Record
   library, cell, view, terminal order, terminal-to-net bindings, source
   polarity, and both DUT reference planes.
2. Author a placed `manifest_level: schematic` manifest for the fixture. Keep
   the DUT, bias sources, AC sources, DC blocks/chokes, loads, grounds, nets,
   placements, and variable bindings explicit. Read
   [schematic-manifest.md](references/schematic-manifest.md).
3. Author a `maestro_multi_analysis_manifest` for the same schematic and
   Maestro view. Declare `dc_op`, independent `y_input`, and independent
   `y_output` tests. Read [ac-dual-manifest.md](references/ac-dual-manifest.md).
4. Validate both manifests offline. For a new target, render the schematic,
   capture saved-OA readback, then apply/read back Maestro. Use the saved
   readback and setup hash for later export or simulation.
5. Verify exported deck signal names and source polarity before extracting
   metrics. Preserve frequency grid, source amplitude, current direction,
   voltage reference plane, and sign convention.

## Initial Coordinates

Derive every DUT variable required by saved schematic expressions before
authoring the Maestro manifest. Select an initial value in this order:

1. Explicit evidence for the same DUT.
2. A comparable saved setup with recorded topology and parameter meaning.
3. A documented conservative topology/PDK-consistent seed.

Record the source of each value and mark inferred values as provisional. An
inferred coordinate is not electrical qualification: require a completed,
physically plausible DC operating-point test before interpreting AC/Y data.
Do not omit a required variable merely because its starting value is inferred.

## Invariants

- `y_input` enables only the input AC source; `y_output` enables only the
  output AC source. Never infer both one-port quantities from mixed excitation.
- Save the DUT-boundary voltage and associated source terminal current for each
  test. A source current alone is insufficient when a series element changes
  the reference plane.
- Define `Y = I_entering_DUT / V_DUT`, `R = real(1/Y)`, and
  `C = imag(Y)/(2*pi*f)`. Use `-I(PLUS)` only after terminal orientation is
  proven by saved schematic/deck evidence.
- Keep DC bias separate from AC excitation. Declare bias variables and preserve
  grouped-anchor constraints when the design contract requires them.
- Every Maestro raw output needs `name`, `output_type`, and `signal_name`;
  point/calculator outputs also need their complete expression.
- Do not invent PDK terminals, CDF parameters, model sections, net names, or
  hashes. Record missing facts in `unresolved` and stop before live OA work.

## Commands

Use explicit paths and identities with the versioned Codify commands; never use
`latest`, GUI focus, or modification time.

```bash
codify schematic create TARGET_AC_DUAL --plan
codify schematic create TARGET_AC_DUAL
codify schematic read TARGET_AC_DUAL

codify maestro validate TARGET_AC_DUAL
codify maestro create TARGET_AC_DUAL --plan
codify maestro create TARGET_AC_DUAL
codify maestro read TARGET_AC_DUAL
```

Read the focused references when authoring the corresponding artifact:

- [Schematic manifest checklist](references/schematic-manifest.md)
- [Maestro AC-DUAL contract](references/ac-dual-manifest.md)
- [Reference-cell comparison](references/reference-cell-comparison.md)
