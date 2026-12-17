# Catalog Use

An approved catalog is compact device-interface metadata derived from readback
evidence. It identifies permitted device IDs, terminal names, and allowed
parameter names; it is not a PDK copy.

- Use the catalog path explicitly supplied by the user or an approved catalog
  tracked under `catalog/`.
- This repository currently has raw device-readback evidence but no approved
  catalog file under `catalog/`. Raw evidence is not a substitute for a
  catalog in a manifest-generation request.
- If no approved catalog is available, ask the user to provide one, or limit
  the result to a topology proposal with every unavailable PDK mapping listed
  in `unresolved`.
- Never copy protected PDK models, callbacks, or OA databases into the
  manifest, references, or response.
