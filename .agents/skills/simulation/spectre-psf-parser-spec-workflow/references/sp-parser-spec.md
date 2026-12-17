# Native Two-Port SP Parser Spec

Use `spectre_sp_psf_extraction_spec` for one native two-port S-parameter matrix
on the simulator's existing reference impedances.

```json
{
  "schema_version": "0.1",
  "kind": "spectre_sp_psf_extraction_spec",
  "test_name": "sp_2port",
  "result_file": "sp.sp",
  "frequency_key": "freq",
  "s_parameters": {
    "S11": {"raw_key": "s11", "unit": "1"},
    "S21": {"raw_key": "s21", "unit": "1"},
    "S12": {"raw_key": "s12", "unit": "1"},
    "S22": {"raw_key": "s22", "unit": "1"}
  },
  "ports": [
    {"name": "PORT0", "reference_impedance_ohm": 50},
    {"name": "PORT1", "reference_impedance_ohm": 50}
  ]
}
```

The top level requires exactly the fields shown. `s_parameters` must contain
exactly `S11`, `S21`, `S12`, and `S22`; each entry has exactly `raw_key` and
unit `1`, and the four raw keys must be unique. `ports` contains exactly two
ordered, uniquely named entries with finite positive reference impedances.
`result_file` must be a literal relative path without `..` or glob
metacharacters.

The parser requires positive frequencies and equal vector lengths. For each
S-parameter it records the complex value, magnitude, wrapped phase, and
`20*log10(magnitude)` in `sparameters.csv`. An exact zero has magnitude zero
and blank phase/dB fields. It does not renormalize ports, export Touchstone, or
derive Y parameters, gain, matching, bandwidth, or stability metrics.
