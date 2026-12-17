# DC Scalar Parser Spec

Use `spectre_dc_psf_extraction_spec` to extract named finite scalars from one or
more literal result files below the explicit PSF root.

```json
{
  "schema_version": "0.1",
  "kind": "spectre_dc_psf_extraction_spec",
  "signals": [
    {
      "name": "supply_delivered_current",
      "result_file": "dcOp.dc",
      "raw_key": "VDD:p",
      "unit": "A",
      "multiplier": -1
    }
  ]
}
```

The top level requires exactly `schema_version`, `kind`, and a nonempty
`signals` list. Each signal requires exactly `name`, `result_file`, `raw_key`,
`unit`, and `multiplier`. Signal names must be unique. A result file is a
literal relative path without `..` or glob metacharacters. The multiplier must
be numeric, finite, and nonzero; use it only for an explicit sign or unit
conversion.

The parser applies

```text
value = raw_value * multiplier
```

and rejects a non-finite transformed value. It writes
`dc_operating_points.json`, preserving the raw and transformed values, declared
units, and source-file identity. It does not classify device regions or decide
whether an operating point passes an experiment.
