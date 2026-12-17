# DC Manifest Contract

Use one named `dc_op` test in a `maestro_multi_analysis_manifest`. It records
the bias state that subsequent AC or SP tests depend on; it is not a
parametric-sweep workflow.

```json
{
  "name": "dc_op",
  "analysis": {"name": "dc", "options": {"saveOppoint": true}},
  "variables": {},
  "simulator_options": {"temp": "<temperature>"},
  "outputs": [
    {"name": "VOUT", "output_type": "net", "signal_name": "/OUT"},
    {"name": "IBIAS", "output_type": "terminal", "signal_name": "/VBIAS/PLUS"}
  ]
}
```

Put shared design variables in the top-level `variables` object. Use the
simulator option for temperature rather than a schematic design variable.
Every signal name, terminal orientation, and unit must come from saved OA or
exported-deck evidence. Record the chosen voltage/current reference planes in
provenance, preserve the immutable creation manifest, and do not infer device
operating conditions from a displayed GUI value.

Validate with `codify maestro validate CELL`; use saved Maestro readback before
L3 export or L4 execution. DC sweeps use the generic manifest
`parametric_sweep` contract only when separately requested.
