---
name: layout-edit-tools
description: Look at an area of a layout as exact numbers, then edit it in one call - fill a gap with tiles on an existing array's grid or with rectangles, grow or cut a tile array, put rule-correct vias or a via stack where metals overlap, move a rectangle's edge flush - through `codify ask look|fill|extend|chop|vias|stretch`, on any PDK and any design. Use for point edits in an open Virtuoso layout (the F9 desk) and whenever a model would otherwise read gaps, offsets or alignment off a screenshot.
---

# Layout edit tools: look, then edit

A model reads a layout picture badly: a 0.3 um offset or a one-tile gap is invisible at chip zoom. These tools
let Virtuoso compute the geometry instead, and turn each common request into one call. They work on any
technology: metal layers come from the technology file (layer function `metal`), via rules from its
constraint group, tile pitch and grid phase from arrays already in the layout. No layer, cell or rule name is
built in; thresholds are arguments.

`TARGET` is a window number (its edit cellview; the F9 message gives it) or `LIB/CELL/VIEW`. Coordinates are
microns in that cellview's frame. **Nothing is saved**: edits stay unsaved for the person to check, save or
discard. Add `--preview` to any edit to see the planned shapes as highlights first, changing nothing.
`--profile P` picks the Bridge profile when it is not the library's default.

## 1. Look

```bash
codify ask look TARGET --at X Y [--radius 15]      # or --box X1 Y1 X2 Y2
```

Prints, for the area:
- **arrays** (tile arrays, including those one level inside instances, in this frame) with tile, pitch and
  extent, and **grid offsets** between arrays of the same pitch ("H is off G's grid by dx 0, dy 0.29");
- **at the cursor**: which array (column and row of the tile) and which instance;
- per metal layer: whether the cursor is on metal, the **free strips** through it (largest horizontal and
  vertical rectangles), **enclosed gaps**, **slivers** narrower than the pitch, **jogs** (outline steps shorter
  than `--jog`, i.e. two shapes that almost line up). Small holes inside meshed tiles are ignored and counted.

The F9 message already carries this report for the area around the cursor; call `look` again only for
another area or another radius. Use the numbers in it for the edit; look at a picture only when the
question is about shape or style, not position.

## 2. Edit verbs

| Ask | Verb | What it does | Built on |
|---|---|---|---|
| "fill the gap with ground grid", "fill to here" | `fill --box ... --like ARRAY [--remainder]` | New tile arrays with ARRAY's tile, pitch and grid phase in every free grid position of the box, packed into few rectangular arrays; `--remainder` fills what is narrower than a tile with rectangles | boolean engine (free space), Python grid planner, `dbCreateSimpleMosaic` |
| "fill with metal" | `fill --box ... --layer L` | Few non-overlapping rectangles covering the free part of the box on L | boolean engine, `dbCreateRect` |
| "extend the array to here / until it hits something" | `extend ARRAY --side left\|right\|top\|bottom [--until C]` | Adds rows or columns while the new tiles are free, never past the cell outline or C | mosaic rows / columns / origin set in place |
| "remove these rows", "clear under the line" | `chop --box ... --array ARRAY` or `--layer L` | Removes the tiles that touch the box (the array splits into rectangular arrays, the first keeps its name), or cuts the box out of every top-level shape on L | grid planner; `leChopShape` |
| "more vias here", "via up to the top metal" | `vias --box ... --from L1 --to L2` | Vias only where L1 and L2 really overlap in the box (holes excluded), as many cuts as the rules allow; a full stack when the layers are apart; skips places that already have a via | `viaGenerateViasInArea` (via engine, constraint group rules) |
| "make it flush with that edge" | `stretch --layer L --rect X1 Y1 X2 Y2 --side S --to C` | Moves one edge of a top-level rectangle to C | rectangle bBox set in place |

Every edit prints what it created, changed or removed, one line each (many vias summed up in one line).
`--json` gives the plan or the readback as JSON. `--clearance D` keeps fills and extensions D away from
other metal (default 0: tiles may touch, as ground meshes do); `--avoid L...` also keeps tiles off metal on
other layers (for example a signal line above a ground mesh).

## Good practice

- One request, one look, one verb. If the note says "here", the cursor in the F9 message is the place; the
  free strip through it is usually the box to fill.
- Prefer `--like` an array next to the gap: the new tiles land on its grid, so nothing is off-grid.
- A via stack over meshed tiles creates every intermediate level; check it with the next DRC of the part.
- Edits are plain database edits: to take one back, use the readback lines (delete what was created) or
  discard the window's edits.
- Arrays inside an instance can be the grid reference (`--like INST/ARRAY`) but are not edited here; edit
  that cell for them.

Implementation: `src/codify_virtuoso/cadence/ask_layout.il` (geometry and edits in Virtuoso),
`ask_layout.py` (report and planners), `cli/ask.py` (verbs); offline tests in `tests/test_ask_layout.py`.
