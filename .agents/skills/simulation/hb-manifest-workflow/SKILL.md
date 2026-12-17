---
name: hb-manifest-workflow
description: Author and validate manifest-owned single-tone harmonic-balance experiments with explicit fundamental, harmonic count, drive-level sweep, and compression evidence contracts.
---

# HB Manifest Workflow

Use this skill to author a single-tone, power-swept harmonic-balance
experiment. The analysis carries its own drive sweep, so it does not follow the
`dc`, `ac`, or `sp` shape; for small-signal gain and bandwidth use
`sp-manifest-workflow` instead.

1. Record the driven port and its `vaDBm` variable, the terminated port, the
   fundamental variable, the harmonic count, the swept drive range, and every
   bias, choke, and DC-blocking element that sets the operating point the large
   signal moves around.
2. Use `schematic-manifest-workflow` for the port fixture. Drive exactly one
   `analogLib/port` with `srcType "sine"` whose `vaDBm` names the swept
   variable, and keep the terminating port `srcType "dc"`.
3. Declare one `hb` test: the tone (`HBTonesNum`, `HBFreq1`, `HBHarm1`,
   `fundfreqs`, `maxharms`), the sweep (`sweep`, `param`, `designVar`, `start`,
   `stop`, `sweepStep`), and convergence (`errpreset`, `tstab`, `autosteady`).
   Add no parametric sweep. Declare outputs in dependency order and take DC
   power from harmonic `0`.
4. Validate offline, then require saved OA/Maestro readback and an L3 deck
   audit before L4 execution or compression extraction.

Read [HB manifest contract](references/hb-manifest.md) while authoring.
`maestro-manifest-workflow` owns the Maestro lifecycle and
`spectre-psf-parser-spec-workflow` owns HB result extraction.
