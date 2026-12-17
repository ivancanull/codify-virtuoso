# Standalone Spectre Campaign And Coordinate Grammar

The campaign is an immutable execution contract. The coordinate file is an
immutable scientific input snapshot. The command supplies the fresh run ID.

```json
{
  "kind": "standalone_spectre_campaign_v1",
  "schema_version": "0.1",
  "maestro": {
    "library": "EXPLICIT_LIBRARY",
    "cell": "EXPLICIT_MAESTRO_CELL",
    "view": "maestro"
  },
  "tests": [
    {"name": "sp_2port", "required_raw_files": ["sp.sp"]}
  ],
  "run_locations": {
    "raw_root": "/explicit/project/raw-run-root"
  },
  "scheduler": {
    "workers_W": 4,
    "batch_size_per_worker_B": 16
  }
}
```

The runner verifies that `raw_root` is the project-configured raw root. The
project config, not this manifest, supplies the Cadence shell and PDK model
root. At `--apply`, it reads the explicit named saved Maestro view, freezes
that readback under `<raw_root>/<run_id>/inputs/`, and exports only from this
run-local snapshot. A campaign manifest must not contain `saved_readback`: a
historical path is not an OA identity. `tests` execute in listed order for each
coordinate. A runner failure preserves all existing test evidence and
continues independent coordinates.

Coordinates own their complete override set. Each override name and value must
be a compact Spectre token, and rendering rejects an override that does not
match exactly one top-level exported-deck parameter. The runner does not infer
defaults, values, units, ranges, or quantization from a coordinate ID.

```json
{
  "kind": "spectre_coordinate_set_v1",
  "schema_version": "0.1",
  "coordinates": [
    {
      "coordinate_id": "g000_p001",
      "overrides": {"Ce": "30f", "Cs": "65f", "Lb": "40p", "Lc": "25p", "Mul": "2"}
    }
  ]
}
```

The runner divides ordered coordinates into waves of `W * B`. It starts all
nonempty worker queues in a wave concurrently, each queue executes at most `B`
coordinates serially, and the next wave starts only after the current one ends.
This scheduling data belongs to the parent raw manifest, never to coordinate
input or result paths. Raw results remain flat:

```text
<raw_root>/<run_id>/<coordinate_id>/<test_name>/{netlist,logs,raw/psf}
```

The runner ends at retained raw evidence. A future task-specific parser reads
only an explicit completed child manifest and its named raw files.
