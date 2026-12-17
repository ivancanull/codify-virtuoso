# AC Transfer Manifest Contract

An AC transfer experiment has one `dc_op` test that establishes bias and one
`ac_transfer` test that enables exactly one excitation. The inactive source
state must be explicit when a fixture includes multiple sources.

```json
{
  "name": "ac_transfer",
  "analysis": {"name": "ac", "options": {"start": "<start>", "stop": "<stop>", "dec": "<points-per-decade>"}},
  "variables": {"AC_IN": "1", "AC_OUT": "0"},
  "outputs": [
    {"name": "VIN", "output_type": "net", "signal_name": "/IN_DUT"},
    {"name": "VOUT", "output_type": "net", "signal_name": "/OUT_DUT"},
    {"name": "IIN", "output_type": "terminal", "signal_name": "/V_AC_IN/PLUS"}
  ]
}
```

The example names are placeholders. Derive all signal names and any current
sign convention from saved schematic and L3 deck evidence. Declare the output
quantity, source amplitude, voltage/current reference planes, frequency grid,
and units in provenance. Do not use this workflow for AC noise, mixed-source
admittance, or impedance extraction; those are separate experiments.
