# PDK Inventory and Device Catalogs

Use this workflow to capture a compact, reproducible PDK reference from the
saved OA library. It is an L2 readback: it enumerates explicit library/cell/view
identities and reads the terminal interface of explicitly selected symbol views.
It does not simulate, alter OA state, or copy PDK model contents.

## Outputs

Write the two project-owned JSON artifacts under the active design project:

```text
<project-root>/captures/library-inventory.json
<project-root>/catalog/<pdk>_devices.json
```

The inventory records the exact PDK library, its OA path and technology
binding, all cells, each cell's views, counts by view, and capture provenance.
The catalog records the FET and BJT identities selected by explicit regular
expressions, their saved `symbol` terminal interfaces, and the SHA-256 of the
inventory it was derived from. Both artifacts identify the scanner path and
SHA-256. Treat the regular-expression classification as a catalog-selection
rule, not electrical qualification.

Neither artifact may contain protected PDK model text. Record canonical model
paths and hashes only when a later, separately authorized task requires model
provenance.

## Connection and Capture Gate

1. Read the project `AGENTS.md` and path configuration. Use the PDK name,
   technology binding, BEOL stack, and bridge environment declared there.
2. Follow the `virtuoso` remote-connection gate with the same explicit bridge
   environment: profile resolution, `status`, `windows`, and `eval '1+2'`.
   Reuse an existing healthy CIW; do not start or restart one after a passing
   gate.
3. Run the scanner with explicit output paths. It repeats only the harmless
   arithmetic probe and performs headless OA reads by library/cell/view name.
4. Review counts, exact technology binding, symbol-read failures, and the
   catalog's inventory hash. A missing expected device or a symbol read failure
   is a capture discrepancy, not a condition to infer data from another view.

## Scanner

Run `scripts/scan_pdk_library.py` with the Python environment that already
contains `virtuoso-bridge`. Pass the bridge configuration using `--bridge-env`;
the script selects it with the bridge runtime API and never prints its values.

```bash
<bridge-python> scripts/scan_pdk_library.py \
  --bridge-env <absolute-project-bridge-env> \
  --library <pdk-library> \
  --expected-technology <technology-library> \
  --pdk-version <pdk-release> \
  --beol-stack <beol-stack> \
  --fet-regex '<fet-cell-name-regex>' \
  --bjt-regex '<bjt-cell-name-regex>' \
  --inventory-output <project-root>/captures/library-inventory.json \
  --devices-output <project-root>/catalog/<pdk>_devices.json
```

The scanner refuses to replace existing artifacts unless `--overwrite` is
given explicitly. Do not use timestamps, GUI focus, or `latest` to choose an
OA state. A new capture may intentionally replace a named reference only when
the caller chooses `--overwrite`.

## Scope and Limitations

- The scanner uses `ddGetObj` for explicit OA library/cell/view enumeration
  and opens only saved `symbol` views in read mode for terminal readback.
- CDF instance parameters are not included: base-cell CDF access is PDK- and
  API-version-specific, while this workflow never creates a temporary device
  instance merely to inspect its parameters.
- FET/BJT selection is declared in the output so a later user can distinguish
  a cell-name classification from an electrical or model-level claim.
- Keep scanner implementation and its tests in this skill source; keep its
  generated JSON artifacts in the design project that requested the capture.
