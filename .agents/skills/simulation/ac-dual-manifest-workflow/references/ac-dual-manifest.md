# AC-DUAL Maestro Manifest

Declare one `dc_op` test and two independent AC tests in a
`maestro_multi_analysis_manifest`:

```json
{
  "tests": [
    {"name": "dc_op", "analysis": {"name": "dc", "options": {"saveOppoint": true}}, "variables": {"AC_IN": "0", "AC_OUT": "0"}, "outputs": []},
    {"name": "y_input", "analysis": {"name": "ac", "options": {"start": "<start>", "stop": "<stop>", "incrType": "Linear", "stepTypeLin": "Step Size", "step": "<step>"}}, "variables": {"AC_IN": "1", "AC_OUT": "0"}, "outputs": []},
    {"name": "y_output", "analysis": {"name": "ac", "options": {"start": "<start>", "stop": "<stop>", "incrType": "Linear", "stepTypeLin": "Step Size", "step": "<step>"}}, "variables": {"AC_IN": "0", "AC_OUT": "1"}, "outputs": []}
  ]
}
```

For both AC tests save the DUT-boundary voltage and the driven source terminal
current, using exact names from the exported deck. Record the formulas and
reference planes in provenance:

```json
{
  "Yin": "-I(V_AC_IN/PLUS) / V(DUT_IN)",
  "Yout": "-I(V_AC_OUT/PLUS) / V(DUT_OUT)",
  "R": "real(1/Y)",
  "C": "imag(Y)/(2*pi*f)",
  "current_sign_convention": "negative of source PLUS current only after terminal-order verification"
}
```

The negative sign is fixture-specific. Verify it in the saved schematic and
exported deck before applying it. Validate before apply, then capture saved
Maestro readback and bind downstream work to its `setup_sha256`. Require
completed status, finite vectors, matching frequency dimensions, and declared
units before publishing `Cin`, `Cout`, `Rin`, or `Rout`.
