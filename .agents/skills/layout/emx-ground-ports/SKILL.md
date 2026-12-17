---
name: emx-ground-ports
description: Set up and check the ground of an EMX extraction and its wrapper - one ground pin G_REF per EM model, all n-port ground terminals joined to G_REF inside the wrapper, G_REF connected to the stage ground outside - and wire it into a stage. Use before extracting a module that carries return current (ground plane, strip, shield, inductor with local ground), when binding an EMX n-port into a stage, or when a substituted EM model changes common-mode stability. Includes an offline checker for pins, port inductance, DC paths, hierarchy wiring and EMX warnings.
---

# EMX ground ports

**Rule: one ground pin per EM model.** An EM-model wrapper exposes its signal pins
and **one** ground pin, `G_REF`. Every ground terminal of the n-port - the reference of every port, and any
extra ground contacts the extraction has - joins `G_REF` **inside the wrapper**. The stage or section connects
each wrapper's `G_REF`, and every device ground, to its one `GND` **outside**. No local ground nets
(`G_LOCAL_1`, `G_LOCAL_2`, ...) appear in the wrapper's pins or in the stage, and the wrapper does
not use global `gnd!` inside.

The ground metal is still extracted. What the rule removes is a separate node per device ground: in the
amplifier, each device ground and the model's ground are the same net.

## Extraction setup

1. **Signal ports** at the signal contacts: edge pins on the conductor layer at the cut, with an access direction
   pointing out of the metal. Both ends of a series conductor (inductor, tail wire, degeneration leg) are signal
   ports; its return current flows in the ground metal of the same extraction.
2. **The reference, at the physical boundary.** `G_REF` is where the extracted ground joins ground that is not
   modelled: the cut edges of a truncated plane or grid, the strap to the main ground. When the real metal
   continues along an edge, cover that edge (edge pins on the ground layer along it, all named `G_REF`), not one
   point. A single small pin far from where the currents land forces all return current into one point: it
   overstates the ground inductance and invents coupling.
3. **Device-ground contacts**, if the extraction defines them (for example at the pins where a transistor
   module's ground lands), are **joined to `G_REF` in the wrapper**. Name them so they can be found (`G_DEV_*`),
   but they never become wrapper pins.
4. **Access direction on every pin**, so EMX does not treat it as internal.

**How Codify passes the reference.** `codify emx run` writes `-p P000=<sig> ... -p G000=<ref> -x G000`: each `-p`
port runs from its label to EMX's ground plane, and `-x` excludes the reference port from the solve. EMX's `--help`
(2024.1) does not say what an excluded port does; measured behaviour shows it acts as a **grounded contact at the
reference label** (ground contacts read a fraction of an ohm DC to it, and moving only that label changes the
extracted L). Labels snap to a metal edge within 4 µm (`--label-snap-distance`); a pin on an edge acts as an edge
port (a small rectangle on an edge gave the same network as a strip along that edge). Document the full command line
with each extraction; `--quasistatic`, used in this project's settings, is not in that EMX's `--help`.

## The wrapper

```
subckt MODEL  A  B  ...  G_REF
  NETWORK ( A G_REF  B G_REF  ...  G_DEV_1 G_REF  G_DEV_2 G_REF ) nport file=...
ends
```

Draw it as a readable schematic (Virtuoso Draw): signal pins left/right, the n-port in the middle, its ground
terminals on rails that join one `G_REF` pin. Generate the symbol natively from that schematic (a named symbol
view when the cell has other interfaces). One wrapper per network (for example P and N).

In the stage, `MODEL.G_REF`, `DEVICE.GND` and every other ground go to the stage `GND`. Check the device
wrappers too: a ground pin tied to global `0` inside a transistor wrapper is still ground, which is now what the
rule wants.

**One owner per piece of metal.** Two separately extracted models that both contain the same ground metal model
it twice; under the one-ground rule both references land on `GND`, so the duplicate shows only as extra parallel
metal. Let one model own the metal, or extract the overlapping region jointly.

## Checks (run before trusting a result)

| # | Check | Pass |
|---|---|---|
| 0 | **Pins, before extracting.** `emx_port_check.py pins <vdraw layout JSON>` on the view that is actually extracted (a module placed inside a section is extracted with the section's pins). An OA readback has no access field. | Signal edge ports with access; `G_REF` as edge pins on the boundary where the metal joins the rest of the ground, not one point inside |
| 1 | **Ideal gate.** Replace the network through the same wrapper with ideal wires/inductors (ground terminals on `G_REF`). | Baseline DC and complex S reproduced (≤ 1e-8) at a set of exact frequencies |
| 2 | **DC connectivity.** `emx_port_check.py dc` on the network with the DC point. | Every ground contact < 1 Ω to the reference; signal ports reported floating, not as ground |
| 3 | **Port inductance.** `emx_port_check.py matrix --freq 10e9,<band edge> --series A:B`. | Series L of the signal element is the intended value; ground-contact self L a few pH when the reference is distributed |
| 4 | **Hierarchy.** `emx_port_check.py netlist <exported deck> --master <wrapper> --ref-terminal G_REF`. | The wrapper exposes no ground pin except `G_REF`; `G_REF` is on the stage ground; no `!` flags |
| 5 | **EMX warnings.** `emx_port_check.py log solver.log`. | No "access direction"/"internal pin"/disconnection messages |

Compare the extracted value of the signal element with the ideal element it replaces (`--series`). A substitution
that changes the inductance by a factor of two is a design change, not a parasitic.

```
S=<this skill>/scripts/emx_port_check.py
python $S pins    layout.json
python $S matrix  network.s4p --ports A,B,G_DEV --freq 10e9,<band edge> --series A:B
python $S dc      network.s4p --ports A,B,G_DEV --ground G_DEV
python $S netlist input.scs   --master WRAPPER[,WRAPPER2] --ref-terminal G_REF
python $S log     solver.log
```

Add `--json` for a record. Keep the record with the task step that uses the model.

## When a substituted EM model breaks common-mode stability

Do not explain it from the port inductances. Run deck-only controls on the exact failing deck, one change at a
time, with a no-edit repeat that must reproduce the failing result exactly: replace each EM model by its ideal
element of the same and of the replaced value, add or remove series inductance at the extracted element, and (as a
diagnosis only) split a ground contact off `G_REF` to see whether it matters. These controls show which part is
necessary, not how much it contributes.

## Lessons

- Separate local device-ground ports (on a narrow strip referenced at one far end) produced a
  common-mode failure that disappeared when the device grounds joined the common ground; the strip and the real
  plane then gave the same amplifier result. This is why the one-ground rule exists.
- A reference that is one small pin at a far edge or corner overstates ground inductance; put `G_REF` along the
  boundary edges.
- Two EM models that each passed failed common mode together, with all grounds common: adding series inductance
  at the extracted Lc removed it. Look at the signal element (its extracted value against the ideal it replaced)
  before redrawing grounds.
