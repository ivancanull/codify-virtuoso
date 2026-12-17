---
name: ac-manifest-workflow
description: Author and validate manifest-owned one-excitation AC transfer experiments with explicit DC bias, frequency, and reference-plane contracts.
---

# AC Manifest Workflow

Use this skill for ordinary small-signal voltage or current transfer analysis
with one enabled AC excitation. For independent one-port admittance and R/C
extraction, use `ac-dual-manifest-workflow` instead.

1. Record DUT/testbench schematic authority, the bias network, the driven AC
   source, the observation plane, and every fixture element between the source
   and DUT boundary.
2. Use `schematic-manifest-workflow` for the fixture, then author one
   `dc_op` test and one `ac_transfer` test in the paired Maestro manifest.
3. Declare the source amplitude/phase variables, one explicit frequency grid,
   raw input/output voltages, and any source terminal current required for the
   transfer reference plane.
4. Validate offline; after applying, require saved schematic/Maestro readback
   and a matching setup hash before deck export or simulation.

Read [AC manifest contract](references/ac-manifest.md) while authoring.
`maestro-manifest-workflow` owns the Maestro lifecycle and `codify-core` owns
provenance and verification policy.
