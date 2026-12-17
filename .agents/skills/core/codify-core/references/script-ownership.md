# Script Ownership

## Decision Rule

Ask in order:

1. Does the code operate on or interpret exactly one design?
2. Which engineering function does it perform?
3. Has the same generic implementation already been reused by another design?

Single-design ownership wins over technical-layer grouping.

## Recommended Design Layout

```text
designs/<design>/
  design.py             create, read, and check schematic/symbol/layout views
  maestro.py            configure, snapshot, and directly run experiments
  export_scs.py         export the design or experiment to Spectre input
  spectre.py            prepare and execute standalone Spectre work
  dc_results.py         design-specific DC normalization and products
  rf_metrics.py         design-specific RF parsing and calculations
  maestro_protocol.py   tests, variables, corners, grids, and tolerances
```

Create only files the design actually needs. A design may own several OA cells
during a staged migration, but document the surviving identity and migration
source explicitly.

## Shared Project Scripts

Use `scripts/` for:

- helpers already reused by multiple designs;
- project-wide identity, manifest, hashing, and path utilities;
- discovery and migration code whose ownership is not yet clear;
- mixed legacy runners awaiting safe decomposition.

Do not extract a shared helper after seeing duplication only once. Keep both
design-owned implementations until their common contract is proven.

## Classification Table

| Function | Location |
| --- | --- |
| Create/read/check one cell or design | `designs/<design>/design.py` |
| Configure that design's Maestro setup | `designs/<design>/maestro.py` |
| Export that design to SCS | `designs/<design>/export_scs.py` |
| Run that design with standalone Spectre | `designs/<design>/spectre.py` |
| Process results meaningful to one design | `designs/<design>/*_results.py` or a semantic metric name |
| Reused pure project helper | `scripts/` |
| One-time OA discovery | `scripts/discovery/` |
| Mixed runner with uncertain boundaries | keep in `scripts/` until split |
| One-run temporary code | the run bundle, not reusable source |

## Migration Discipline

Place exact copies first when behavior must remain frozen. Consolidate and
rename one entry at a time. Keep legacy entry points until the replacement has
passed its selected verification level and no active process uses the legacy
path.
