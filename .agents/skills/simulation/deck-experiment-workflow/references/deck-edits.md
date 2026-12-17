# Deck Edits

A deck is read as logical statements: a line continues the previous statement
when that line ended with a backslash or starts with `+`. Statements inside
`subckt ... ends` carry the subcircuit's name, so an instance inside a
subcircuit is addressed by subcircuit and instance. Every edit names its
target and must match exactly once.

## Edit kinds

| `kind` | Fields | What it changes |
| --- | --- | --- |
| `corner` | `section`, `temperature`, optional `model_library` | The three edits Maestro makes for a model/temperature corner: `section=` on the model-library include, `temperature=` on the top-level `parameters` statement, `temp=` in `simulatorOptions`. `tnom` is left alone. |
| `parameters` | `values` (`{name: value}`) | Design variables on the top-level `parameters` statements: each variable must be declared on exactly one of them (a testbench's own and a fixture's may coexist), and that one is edited; subcircuit-level `parameters` statements are never touched. |
| `statement` | `first_token`, `values`, optional `subckt`, `contains` | `name=value` assignments on one statement: an instance (`I0`), an analysis (`sp`, `sweephb`), `simulatorOptions`, an `include` picked by `contains`. Each name must appear exactly once on that statement. |
| `replace_statement` | `first_token`, `text`, optional `subckt`, `contains` | One whole statement; `text` ends with a newline. |
| `subckt` | `name`, `text` | One whole `subckt NAME ... ends NAME` block; `text` starts with `subckt NAME`. |
| `insert` | `text`, optional `subckt` | New statements added just before the subcircuit's `ends` (or at the end of the deck without `subckt`); nothing existing changes. Used by substitution tests (`codify_virtuoso.analysis.substitute`) for shorts and n-ports. `text` ends with a newline. |
| `text` | `old`, `new` | Exactly-once substring replacement, the escape hatch. |

Values are written verbatim: give the unit suffix yourself (`100u`,
`1.0e-04`, `10u`).

In a cases file an edit may carry `"tests": ["hb_diff"]` to apply to those
tests of the case only; without it the edit applies to every test. An
analysis-sweep edit needs this, because the sweep statement exists in one
deck and the exactly-once rule refuses it in the others.

## The verified catalog

Edits that have been validated against Maestro-made decks or by inspection of
the rendered deck. Reuse these forms rather than inventing new ones.

- **PVT corner**: `{"kind": "corner", "section": "<model section>", "temperature": 125}`.
  Validated by diffing against the Maestro corner point's own netlist: the two
  differ in exactly these three lines, and standalone results agree with the
  Maestro corner run to 1e-4.
- **Design variable**: `{"kind": "parameters", "values": {"VDD": "1.2"}}`.
- **Instance parameter inside a subcircuit** (a reference current, an emitter
  length): `{"kind": "statement", "first_token": "I0", "subckt": "BIAS_GEN", "values": {"dc": "1.0e-04"}}`.
- **Analysis sweep grid** (a finer HB power step): `{"kind": "statement", "first_token": "sweephb", "values": {"stop": "-2", "step": "0.25"}}`.
- **Simulator option** (`pivrel` for a stability cross-check): `{"kind": "statement", "first_token": "simulatorOptions", "values": {"pivrel": "0.1"}}`.
- **Harmonics**: `{"kind": "text", "old": "maxharms=[5]", "new": "maxharms=[9]"}`.
- **Subcircuit body** (a different bias network): `{"kind": "subckt", "name": "BIAS_GEN", "text": "subckt BIAS_GEN ...\n...\nends BIAS_GEN\n"}`.

## Validating a new edit class

The first time an edit class is used, make the same condition once in Maestro
(a corner, a variable value) and `diff` the exported point netlist against the
edited deck. Accept only when the diff shows the intended lines and nothing
else, and the two results agree. Record that validation in the task; later
uses cite it.

## The cases file

`codify deck run` takes one file with exactly these keys.
Deck paths are relative to the file. Each case names the tests it runs and
its edits; `parameters` documents the resolved variables for the record.

```json
{
  "kind": "deck_experiment_cases_v1",
  "source": {
    "decks": {"dc_op": "../freeze/netlist/dc_op/input.scs", "sp_4port": "../freeze/netlist/sp_4port/input.scs"},
    "required_raw_files": {"dc_op": ["dcOp.dc", "dcOpInfo.info"], "sp_4port": ["sp.sp"]}
  },
  "cases": {
    "nominal_27C": {"tests": ["dc_op", "sp_4port"], "edits": [], "parameters": {"corner": "nominal", "temperature": 27}},
    "slow_125C": {
      "tests": ["dc_op", "sp_4port"],
      "edits": [
        {"kind": "corner", "section": "ss", "temperature": 125},
        {"kind": "statement", "first_token": "I0", "subckt": "BIAS_GEN", "values": {"dc": "1.0e-04"}}
      ],
      "parameters": {"corner": "slow", "temperature": 125, "iref_scale": 0.9}
    }
  }
}
```
