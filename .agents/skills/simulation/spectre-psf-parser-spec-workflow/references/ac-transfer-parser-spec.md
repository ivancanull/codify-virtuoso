# Measured AC-Transfer Parser Spec

Use `spectre_ac_transfer_psf_extraction_spec` for a transfer between two saved
complex voltage or current vectors in one literal AC result file.

```json
{
  "schema_version": "0.1",
  "kind": "spectre_ac_transfer_psf_extraction_spec",
  "result_file": "ac.ac",
  "frequency_key": "freq",
  "input": {
    "name": "measured_input_voltage",
    "raw_key": "VIN_AC"
  },
  "output": {
    "name": "measured_output_voltage",
    "raw_key": "VOUT_AC"
  },
  "signal_unit": "V",
  "transfer_name": "vout_over_vin"
}
```

The top level requires exactly the fields shown. Each endpoint requires exactly
`name` and `raw_key`. `result_file` must be a literal relative path without
`..` or glob metacharacters; all names, keys, and units must be nonempty.

For every positive frequency, the parser requires equal frequency/input/output
vector lengths and a nonzero measured input. It computes:

```text
H(f) = output(f) / input(f)
|H| = abs(H)
phase_deg = atan2(imag(H), real(H)) * 180 / pi
gain_db = 20 * log10(|H|)
```

It writes `ac_transfer.csv`. An exact zero output produces a `zero_transfer`
row with zero complex transfer and magnitude, and blank phase and dB fields;
other rows have status `ok`. The parser does not interpolate, unwrap phase, or
derive bandwidth, DC gain, device figures of merit, or stability.
