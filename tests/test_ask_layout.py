"""Offline tests of the F9 layout tools (synthetic geometry, generic names)."""

from codify_virtuoso.cadence import ask_layout as al


def region(arrays=(), metal=(), area=(0, 0, 20, 10), layer="M1"):
    tiles = [[[x1, y1], [x2, y2]] for x1, y1, x2, y2 in metal]
    data = {
        "cellview": "LIB/TOP/layout", "box": [[area[0], area[1]], [area[2], area[3]]], "grid": 0.005,
        "layers": [{"layer": layer, "metal_area": 0, "holes_ignored": 0,
                    "metal": [[[x1, y1], [x2, y1], [x2, y2], [x1, y2]] for x1, y1, x2, y2 in metal],
                    "metal_tiles": tiles,
                    "free_h": [[[r[0], r[1]], [r[2], r[3]]] for r in al.subtract(area, metal)],
                    "free_v": [[[r[0], r[1]], [r[2], r[3]]] for r in al.subtract(area, metal)]}],
        "arrays": [dict(a) for a in arrays], "instances": [], "shapes": [], "vias": [],
    }
    return al.Region.from_json(data)


def tile_array(name, x, y, cols, rows, pitch=1.0, layer="M1"):
    return {"name": name, "master": "LIB/TILE/layout", "xy": [x, y], "rows": rows, "columns": cols,
            "pitch": [pitch, pitch], "bbox": [[x, y], [x + cols * pitch, y + rows * pitch]],
            "tile_bbox": [[0, 0], [pitch, pitch]], "tile_layers": [layer]}


def test_pack_covers_cells_once():
    cells = {(i, j) for i in range(4) for j in range(3)} - {(1, 1)}
    rects = al.pack(cells)
    covered = [(i, j) for i1, j1, i2, j2 in rects for i in range(i1, i2) for j in range(j1, j2)]
    assert sorted(covered) == sorted(cells)


def test_subtract_leaves_frame():
    free = al.subtract((0, 0, 10, 10), [(2, 2, 8, 8)])
    assert abs(sum(al.width(r) * al.height(r) for r in free) - 64) < 1e-9


def test_fill_array_on_reference_grid_avoids_metal():
    a = tile_array("G", 0.3, 0, 3, 10)                       # occupies x 0.3..3.3
    r = region([a], metal=[(0.3, 0, 3.3, 10), (10, 0, 12, 10)])
    ops = al.plan_fill_array(r, "G", (3.3, 0, 20, 10))
    xs = sorted(op[5][0] for op in ops)
    assert xs and all(abs(((x - 0.3) % 1.0)) < 1e-6 or abs(((x - 0.3) % 1.0) - 1.0) < 1e-6 for x in xs)
    for op in ops:                                           # nothing overlaps the 10..12 block
        x, y = op[5]
        assert x + op[7] * 1.0 <= 10 + 1e-6 or x >= 12 - 1e-6


def test_fill_array_remainder_rectangles():
    a = tile_array("G", 0, 0, 2, 10)
    r = region([a], metal=[(0, 0, 2, 10)], area=(0, 0, 5.5, 10))
    ops = al.plan_fill_array(r, "G", (2, 0, 5.5, 10), remainder=True)
    kinds = [op[0] for op in ops]
    assert "array" in kinds and "rect" in kinds
    rect = [op for op in ops if op[0] == "rect"][0]
    assert abs(rect[3][0][0] - 5.0) < 1e-6 and abs(rect[3][1][0] - 5.5) < 1e-6


def test_extend_stops_at_metal_and_limit():
    a = tile_array("G", 0, 0, 2, 4)
    r = region([a], metal=[(0, 0, 2, 4), (7, 0, 9, 4)])
    assert al.plan_extend_array(r, "G", "right") == [["setArray", "G", 4, 7, [0.0, 0.0]]]
    assert al.plan_extend_array(r, "G", "right", until=4.0) == [["setArray", "G", 4, 4, [0.0, 0.0]]]


def test_chop_splits_array():
    a = tile_array("G", 0, 0, 6, 1)
    r = region([a], metal=[(0, 0, 6, 1)])
    ops = al.plan_chop_array(r, "G", (2, -1, 4, 2))
    assert ops[0] == ["setArray", "G", 1, 2, [0.0, 0.0]]
    assert ops[1][0] == "array" and ops[1][5] == [4.0, 0.0] and ops[1][7] == 2


def test_look_reports_offgrid_and_jog():
    a = tile_array("G", 0, 0, 4, 4)
    b = tile_array("H", 4, 0.29, 4, 4)
    r = region([a, b], metal=[(0, 0, 4, 4), (4, 0.29, 8, 4.29)])
    r.layers["M1"].metal = [[(0, 0), (4, 0), (4, 0.29), (8, 0.29), (8, 4.29), (4, 4.29), (4, 4), (0, 4)]]
    text = al.look_text(r, (10, 5))
    assert "H is off G's grid by dx 0, dy 0.29" in text
    assert "jog 0.29" in text
    assert "free strip through the cursor" in text


def test_skill_forms():
    s = al.apply_skill(5, [["rect", "M1", "drawing", [[0, 0], [1.5, 2]]]])
    assert 'askLayoutApply(5 list(list("rect" "M1" "drawing" list(list(0 0) list(1.5 2)))))' in s
    assert al.target_value("LIB/C/layout") == '"LIB/C/layout"'
