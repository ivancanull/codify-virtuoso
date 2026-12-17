---
name: emx-ground-ports
description: Review EMX port placement, ground references, n-port wrapper wiring and saved solver evidence. Use the offline checker to inspect pins, network data, hierarchy and warnings.
---

# EMX ground ports

Start with the project's return-current model. Identify the metal included
in each extraction, the boundary to the rest of the system, the port order
and the intended connections at that boundary. Check for missing conductors
and metal counted in more than one model.

## Extraction inputs

- Match signal and reference pins to their intended contacts in the actual
  extraction view. Check each pin's layer, extent and access direction.
- Identify which contacts share an electrical reference and which carry
  distinct return currents. Preserve any separation required by the model.
- In `codify emx run`, each port has a unique ID and a pin label. The command
  builder emits `-p <id>=<pin>` for each entry and `-x <id>` for entries
  marked `reference`. Review the recorded solver command, port map and log.
  Confirm the installed solver's behavior for the chosen settings before
  interpreting the network.

## Example with one common reference

For a model with two signal ports and one shared reference, a wrapper could
use the following terminal order.

```text
subckt MODEL A B G_REF
  NETWORK (A G_REF B G_REF) nport file="network.s2p"
ends MODEL
```

Check the network's port mapping and the parent net connected to `G_REF`.
If the project models separate return contacts, preserve those terminals
and verify their parent connections individually. The checker's common
reference warnings reflect an assumption that may differ from that design.

## Offline inspection

The [checker](scripts/emx_port_check.py) requires NumPy and reads saved files.
Run from this skill directory. The example uses a four-port file whose
ordered ports are `A,B,G1,G2`. Substitute the actual file, port names,
frequencies, resistance limit and wrapper name.

```bash
checker=scripts/emx_port_check.py
python "$checker" pins layout.json --reference G_REF
python "$checker" matrix network.s4p --ports A,B,G1,G2 --freq 1e9,2e9 --series A:B
python "$checker" dc network.s4p --ports A,B,G1,G2 --ground G1,G2 --max-ohm 1
python "$checker" netlist input.scs --master WRAPPER --ref-terminal G_REF
python "$checker" log solver.log
```

Append `--json` to any command for structured output.

| Command | How to interpret it |
| --- | --- |
| `pins` | Review pin geometry and access flags against the intended boundary. OA readback may lack access information. |
| `matrix` | Check the actual frequency selected. The script uses the nearest sample and skips zero frequency. The impedance matrix assumes open ports. The `--series` estimate shorts the other ports to the reference. |
| `dc` | Inspect the lowest sample's frequency. Claim DC coverage only when it is zero. The ground check uses the resistance with the other ports shorted and the supplied threshold. |
| `netlist` | Inspect subcircuit instances and the parent nets bound to their terminals. Use `--ground-terminals` for named contacts. Confirm the expected instances were found. |
| `log` | Review flagged solver messages in context. Check the recorded ports against the expected list. |

If a substitution changes circuit behavior, compare the exact wrapper,
port map and terminations before assigning a cause. When authorized, use
controlled comparisons with a reference network and record the conditions
and results separately.
