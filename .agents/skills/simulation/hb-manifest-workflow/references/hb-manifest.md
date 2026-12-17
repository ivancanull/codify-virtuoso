# Single-Tone HB Manifest Contract

The supported contract is one `hb` test sweeping drive level at one
fundamental. The fixture and provenance must bind the driven port, its
`vaDBm` variable, the fundamental variable, and the harmonic count; together
they define what every harmonic-indexed output means.

```json
{
  "name": "hb_linearity",
  "analysis": {
    "name": "hb",
    "options": {
      "HBTonesNum": "1", "HBFreq1": "<fundamental-variable>", "HBHarm1": "<harmonics>",
      "fundfreqs": ["(<fundamental-variable>)"], "maxharms": ["<harmonics>"],
      "oversample": ["1"], "selectharm": "diamond",
      "sweep": "Variable", "param": "<drive-variable>", "designVar": "<drive-variable>",
      "rangeType": "Start-Stop", "start": "<dBm>", "stop": "<dBm>",
      "stepTypeLin": "Step Size", "sweepStep": "<dB>",
      "errpreset": "conservative", "signalLevel": "Moderate",
      "tstab": "auto", "autotstab": "yes", "autosteady": "yes",
      "HBTranSteady": true, "HBTranMode": "Decide automatically",
      "z0": "<ohms>", "outType": "voltage", "lsspWizardState": "Disable"
    }
  },
  "variables": {},
  "outputs": [
    {"name": "Pin_del",  "output_type": "point", "expression": "dbm(pvi('hb \"/<in-node>\" 0 \"/<in-port>/PLUS\" 0 '(1)))"},
    {"name": "Pout",     "output_type": "point", "expression": "dbm(pvi('hb \"/<out-node>\" 0 \"/<out-port>/PLUS\" 0 '(1)))"},
    {"name": "Gain_HB",  "output_type": "point", "expression": "(Pout - Pin_del)"},
    {"name": "PDC_HB",   "output_type": "point", "expression": "dbm(pvi('hb \"/<supply>\" 0 \"/<supply-src>/PLUS\" 0 '(0)))"},
    {"name": "IP1dB",    "output_type": "point", "expression": "cross(Gain_HB (Gain_HB_Small - 1) 1 \"falling\")"}
  ]
}
```

`fundfreqs` restates `HBFreq1` in parenthesised list form and both are
required. `HBHarm1` and `maxharms` must agree; they bound which
`vh('hb "<node>" '(n))` outputs resolve, and a harmonic above the declared
count returns nothing rather than failing. `lsspWizardState: "Disable"` keeps
the large-signal SP wizard off, so any `xdb*`/`lssp*` keys a readback shows are
dormant state, not settings.

## The fixture binding

The analysis sweeps a variable and never touches the circuit. The drive level
reaches the DUT only because the driven port reads the same variable:

| role | cell | required parameters |
| --- | --- | --- |
| driven | `analogLib/port` | `num "1"`, `srcType "sine"`, `freq` → fundamental, **`vaDBm` → drive variable**, `r` |
| terminating | `analogLib/port` | `num "2"`, `srcType "dc"`, `r` |

`param` and `designVar` must both name that drive variable. If `vaDBm` names
anything else, the sweep runs and changes nothing.

## Output rules

Declare outputs in dependency order: later expressions reference earlier ones
by name. Three idioms are easy to get wrong.

- **DC power is harmonic `0`** of the HB result, `pvi(... '(0))`. A separate DC
  analysis gives a different number because it misses the DC shift the large
  signal causes.
- **`pvi` takes a node and a terminal**, in `node 0 terminal 0` order; it is
  power, so both halves are required. `vh` alone gives voltage only.
- **`cross` needs its direction**, `cross(expr target 1 "falling")`. Without it
  a ripple on the gain curve can return a rising crossing far from compression.

Every expression contains double quotes and reaches SKILL through JSON: escape
them, or `maeAddOutput` fails with a parse error that does not name the output.

## Rejections and cost

Do not add a parametric sweep beside an HB test; the analysis owns its sweep.
Do not represent a compression measurement as an AC or SP transfer. One HB
point costs far more than one AC point and the sweep multiplies it, so size
`sweepStep` from a measured coordinate rather than from the default.

Before believing a result, audit the exported deck: `hb` present with the
expected funds and harms, the sweep on the deck rather than in the GUI only,
`vaDBm` on the port you meant to drive, and the netlisted view of every
hierarchical cell the one intended — the switch view list is per test, and a
setup whose `dc` and `sp` tests resolve a different view from `hb` gives an
operating point belonging to a different circuit.
