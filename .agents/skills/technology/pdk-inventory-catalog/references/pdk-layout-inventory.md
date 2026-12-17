# PDK Layout Inventory

Use this workflow to record what each PDK device's layout PCell draws, so a
layout canvas, placer, or router can use the device without opening it by
hand. It is a read-only capture: devices are evaluated in a scratch layout
cellview opened in mode `"s"`, read, and purged. Nothing is saved, and no OA
library, cell, or view is created, modified, or deleted.

## Command

```bash
codify layout inventory (DEVICE... | --all-layout-cells) \
  --scratch-library <library attached to that technology> \
  --scratch-cell <unused cell name> \
  (--set <name> | --output-dir /absolute/path/to/output) \
  [--library <pdk-library>] [--expected-technology <technology-library>] \
  [--parameter-sets <sets.json>] [--marker-layer marker] [--plan]
```

- The Bridge environment and profile come from the workspace
  (`config/project.toml`); `--library` and `--expected-technology` default to
  its logical technology library.
- `--set NAME` writes to the workspace's named device set,
  `vdraw/symbols/_layout/<NAME>/` by default (`[layout] layout_inventory_dir`).
- `--plan` validates the selection and parameter sets and names the outputs
  without contacting Virtuoso.
- `--scratch-library` must be a library attached to the PDK technology
  (checked against `--expected-technology`) and must not contain a cell named
  `--scratch-cell`. The scratch cellview is opened `"s"` and purged after every
  device; an open cellview of that name that is not a scratch view stops the
  run.
- The output is PDK-derived. Keep it in the consuming project outside Git.
  The command refuses to replace any existing file in the output directory.
- One SKILL call reads one device evaluation; a full device library takes
  seconds.

## Outputs

`<cell>.json` per device and `layout-index.json` (a hyphen cannot occur in a
cell name, so the index never collides with a device). The index records the
library, technology, scratch identity, Bridge evidence, tool path and SHA-256,
per-device status, file hash, and timing; its `status` ends `completed` or
`interrupted`.

Each device file holds `cdf.parameters` (name, prompt, type, default, units)
and one entry in `evaluations` for the PCell defaults (`pcell_default`, no
parameters passed) plus one per explicit parameter set. An evaluation has:

| Field | Content |
| --- | --- |
| `status`, `reason`, `messages` | `evaluated`, `refused`, `empty`, or `failed` and why |
| `bbox` | instance box at origin, `R0` |
| `parameters` | evaluated submaster parameters (name, type, value) |
| `cdf_default_check` | each submaster value against the CDF default of the same name |
| `terminals` | name, direction, and each pin figure (kind, layer, purpose, box); a terminal may have several pins or none |
| `lpps` | every layer-purpose pair drawn, nested levels included |
| `layers` | the flattened shapes per layer-purpose pair, in the instance frame: `rect` and other boxes as `box`, `polygon` and `pathSeg` as `points`, `path` as centerline `points` plus `width`, `label` as `at` plus `text`; `depth` is the hierarchy level (nested instances and simple-mosaic elements are expanded) |

A path's width is not folded into its points, and the instance box includes
label extents; the shape envelope can therefore be smaller than `bbox`.

## Status

- `refused`: a label on the marker layer, or no shapes other than marker
  shapes and labels. A PCell that rejects its parameters or a PDK option
  (for example a restricted device or an oxide option) usually returns such a
  submaster; the label texts are in `messages`. Treat it as a fact about the
  PDK configuration, not as device geometry.
- `empty`: the evaluation drew nothing.
- `failed`: the instance could not be created, or the read raised a SKILL
  error (kept in `messages`), or an explicit set named a parameter the PCell
  does not have. The exit status is non-zero when any evaluation failed.

## Explicit parameter sets

```json
{"<cell>": [{"name": "wide", "values": {"<param>": "1u", "<int param>": 2}}]}
```

Parameter types are taken from the PCell-default evaluation of the same
device; booleans accept `true`/`false` or `"TRUE"`/`"FALSE"`. CDF callbacks do
not run, so pass every dependent parameter the PCell needs.
