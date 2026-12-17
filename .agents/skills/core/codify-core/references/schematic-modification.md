# Schematic Modification From A Manifest

Use this flow only when the user explicitly authorizes replacing the named OA
view. A modified manifest is a new immutable revision. It does not authorize
an implicit OA overwrite.

1. Validate the new netlist manifest, then create and dry-run a new placed
   schematic manifest revision.
2. Allocate distinct, fresh evidence directories for deletion and rendering.
3. Delete exactly the explicit configured design-library cellview with the
   versioned delete command. It records the pre-delete identity, verified
   Bridge evidence, result, and post-delete absence check.
4. Immediately invoke the existing versioned renderer with `--apply` against
   that same explicit target and its new manifest revision.
5. Accept the replacement only when the renderer completes its zero-warning
   Cadence checks, saved-OA, and netlist-connectivity gates. The delete
   evidence and render evidence together are the modification provenance.

```bash
codify schematic create <cell> --manifest <new_schematic_manifest.json> --plan   # offline dry run
codify schematic create <cell> --manifest <new_schematic_manifest.json> --overwrite
```

`--overwrite` runs the whole flow with one fresh evidence root
`designs/<cell>/evidence/schematic-overwrite-<stem>-<sha16>-attempt-NNN/`:
pre-change schematic and netlist readbacks, the versioned delete (`delete/`),
the render (`render/`), and post-change readbacks. A lone delete is
`codify view delete <cell> <view> --apply`; task Python with its own evidence
locations calls `codify_virtuoso.operations.schematic.render_manifest` and
`codify_virtuoso.operations.maestro.delete_saved_view` directly.

The delete command refuses a view that an open Maestro session holds; close
that session first. For a Maestro view whose variable values change, do not
replace the view at all: use `codify maestro apply-point` (see
`maestro-manifest-workflow`).

Do not delete a cell, another view, a non-configured library, or the evidence
from its previous render. Do not use direct CIW commands, filesystem deletion,
or an ad hoc replacement script.
