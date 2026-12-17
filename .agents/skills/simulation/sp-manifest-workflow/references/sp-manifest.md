# Two-Port SP Manifest Contract

The supported result contract requires exactly one DC operating-point test and
one SP test. The fixture and provenance must bind ordered ports `P1`, `P2` and
a positive reference impedance in ohms; they define the reported reference
plane and Touchstone `Z0`.

```json
{
  "name": "sp_two_port",
  "analysis": {"name": "sp", "options": {"start": "<start>", "stop": "<stop>", "dec": "<points-per-decade>"}},
  "variables": {},
  "outputs": [
    {"name": "S11", "output_type": "point", "expression": "sp(1 1 ?result \"sp\")"},
    {"name": "S21", "output_type": "point", "expression": "sp(2 1 ?result \"sp\")"},
    {"name": "S12", "output_type": "point", "expression": "sp(1 2 ?result \"sp\")"},
    {"name": "S22", "output_type": "point", "expression": "sp(2 2 ?result \"sp\")"}
  ]
}
```

Keep the companion `dc_op` test's raw net and terminal-current outputs explicit
so `export_saved_maestro_results.py` can produce DC CSV and `.s2p` artifacts
from one recorded history. Do not represent a true port fixture as an AC
transfer or infer S-parameters from Y data. The exporter reads the completed
SP result directly in standard `S11`, `S21`, `S12`, `S22` order and rejects a
missing/ambiguous history, nonmatching grid, or nonpositive `Z0`.
