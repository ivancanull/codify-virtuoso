---
name: pdk-inventory-catalog
description: Capture a compact, read-only OA PDK inventory and selected device catalog with explicit library, technology, and Bridge identities.
---

# PDK Inventory Catalog

Use this skill to capture a reproducible PDK inventory or a selected FET/BJT
device-interface catalog. Read
[pdk-inventory-and-device-catalog.md](references/pdk-inventory-and-device-catalog.md)
before performing a capture.

Use `virtuoso` for the remote connection gate, then invoke
[scan_pdk_library.py](scripts/scan_pdk_library.py) with explicit library,
technology, selection regular expressions, Bridge environment, and output
paths. The capture is L2 readback only: it does not alter OA state, simulate,
or copy protected model content. Treat missing devices and symbol-read errors
as capture discrepancies, not facts to infer from another view.

For the layout counterpart (each device's evaluated layout PCell: status,
instance box, terminal pin figures, layer-purpose pairs, flattened shapes,
and CDF parameters), read
[pdk-layout-inventory.md](references/pdk-layout-inventory.md) and run
`codify layout inventory` inside the design workspace.
