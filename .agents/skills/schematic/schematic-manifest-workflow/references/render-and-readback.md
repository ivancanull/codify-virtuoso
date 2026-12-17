# Render And Readback

Validate offline with `codify schematic validate MANIFEST_PATH` (or
`codify schematic create CELL --plan`, which also checks the target against
CELL, the configured library and the manifest view). Render with
`codify schematic create CELL [--manifest FILE] [--structural-parameter N=I]...`
only for a fresh target identity; it writes fresh evidence
`designs/CELL/evidence/schematic-create-<stem>` and refuses an existing one.
Task Python with its own evidence directory calls
`codify_virtuoso.operations.schematic.render_manifest`. Its required gates are:

1. If `placement_clearance.minimum` is declared, transformed read-only master
   selection boxes pass before any target mutation.
2. `schCheck` and `dbSave` complete with zero warnings for every transaction.
3. If placement clearance is declared, saved instance boxes pass the same
   threshold after `dbSave`; this is the authoritative non-overlap result.
4. Saved-OA readback matches the declared instance topology, port names,
   port-to-net bindings, and resolved parameters.
5. The exported Spectre netlist contains the declared variables and has the
   expected terminal connectivity.

A manifest may target any schematic-type view, such as
`schematic_alt`, beside a cell's default `schematic`. The top view comes
from the manifest `view`; every sub-cell resolves through the netlister's switch
view list. When the hierarchy below the target uses non-default views, declare
them in `switch_view_list` (for example
`["schematic_alt", "spectre", "schematic", "veriloga"]`). The renderer
sets that list only for its netlist export, restores the original, and records
it in the netlist evidence. Without it, sub-cells fall back to the default list
and the netlist gate checks the wrong hierarchy.

The renderer records these facts in its immutable run evidence and returns
`verified` only when every applicable gate passes. It does not open a GUI window or
capture a screenshot.

After any manual OA edit, the creation manifest becomes historical provenance.
Use `codify schematic read CELL [--view VIEW]` to write
one `schematic_saved_oa_readback_manifest` (`designs/CELL/schematic-readback.json`,
or `<VIEW>-readback.json`; `codify netlist read` writes the compact netlist
readback). Later work must reread that exact
view and require matching `saved_schematic_sha256`; stop on drift rather than
recovering facts from a stale creation manifest.

`scripts/read/export_symbol_geometry.py <source> <output>` writes read-only
geometry for exactly the symbol masters one schematic manifest or saved
geometry readback uses, as new evidence JSON. `--cache` also stores it per
`<lib>/<cell>/<view>.json`; `--check-anchors` compares the predicted pin
positions with the readback, and `--orientation-probe` checks Codify's point
transform against Virtuoso's `dbTransformPoint` for every orientation. It never
edits a symbol.

The reader emits a concrete netlist contract only when saved topology supports
it. It emits a schematic contract only if the OA reader exposes every required
placement fact; never invent missing placement.
