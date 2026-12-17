# Manifest Authoring

Manifest level is structural, not a revision, approval, renderer-status, or
evidence-maturity label. The only levels are `netlist` and `schematic`.

## Netlist

Start every design fact as a `schema_version: "0.2"`,
`manifest_level: "netlist"` manifest. Declare ports, nets, instances,
terminal-to-net bindings, and explicit parameters. Do not include placement.
For every top-level pin/port, its name must exactly equal its bound net name.
Validate a saved netlist with `scripts/manifest/validate_netlist_manifest.py`
before placement or a Virtuoso operation.

## Schematic

Create a new immutable revision with `manifest_level: "schematic"`. Preserve
the exact netlist topology and add `placement.xy` plus
`placement.orientation` for every instance and top-level port. Do not create
or replace OA while converting a netlist into a schematic manifest.

When non-overlap is part of the experiment contract, declare a positive
clearance in schematic units:

```json
"placement_clearance": {"minimum": 0.5}
```

The renderer then checks every visible instance pair twice: first from
read-only master-symbol selection boxes transformed to the declared placement,
before target deletion or creation; and again from authoritative saved
instance `bBox` values after `dbSave`. The preflight catches invalid placement
without mutating OA, while the saved check captures instance names and
inherited-property displays that can enlarge the final box.

Place current unapproved revisions in `manifests/develop/`. When a revision has
a successor, move the superseded source to `manifests/archive/` without
rewriting its evidence. Copy the exact verified input to
`manifests/examples/<task>/` only after user approval.
