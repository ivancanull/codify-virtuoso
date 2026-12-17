# Metric-Neutral HB Parser Spec

Use `spectre_hb_psf_extraction_spec` to extract declared complex harmonic
phasors at every point of one saved scalar sweep.

```json
{
  "schema_version": "0.1",
  "kind": "spectre_hb_psf_extraction_spec",
  "test_name": "hb_swing_thd",
  "parent_result_file": "sweephb_hb_fd.sweep",
  "sweep": {
    "name": "input_source_peak",
    "raw_key": "Vin",
    "unit": "Vpeak"
  },
  "point_result_file_pattern": "sweephb-*_hb.fd.pss_hb",
  "frequency_key": "freq",
  "signals": [
    {
      "name": "loaded_output_voltage",
      "raw_key": "VOUT_LOAD",
      "unit": "Vpeak",
      "multiplier": 1
    }
  ]
}
```

The top level and nested objects require exactly the fields shown. The parent
file is a literal relative path. The point pattern is relative and contains
exactly one `*`, which represents a decimal point index; matched indices must
be contiguous from zero. Signals are nonempty and uniquely named, and each
multiplier is numeric, finite, and nonzero.

The parent sweep vector must be real and have one value per point file. Every
point must share the same harmonic grid, beginning with DC and a positive
fundamental followed by `2*Fin`, `3*Fin`, and so on. Signal vectors must match
that grid.

The parser writes `hb_spectrum.csv` with:

```text
sweep_index,sweep_value,sweep_unit,harmonic_index,frequency_hz,
signal_name,raw_key,unit,real,imag,magnitude,phase_deg,status
```

Each phasor is multiplied by the declared multiplier. Exact zeros use status
`zero_signal` with blank phase; other rows use `ok`. This parser is deliberately
metric-neutral: it does not calculate THD, Vpp, gain, power, compression, or
pass/fail criteria.
