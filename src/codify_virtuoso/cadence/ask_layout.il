; Ask Claude layout tools: a geometry report of an area ("look") and a small set of edit operations
; applied in one call, for the F9 desk. Loaded after ask_claude.il (uses its JSON helpers).
;
; Built on Virtuoso's own engines so the answers are exact, not read off a picture:
;   - Area Boolean Engine (abeInit / abeLayerFromCellView / abeLayerAndNot / abeLayerMergeTiles /
;     abeIslandIterator): merged metal, free space and maximal free strips through every hierarchy level.
;   - Via engine (viaGetViaOptions / viaGenerateViasInArea): rule-correct via arrays and whole via stacks.
;   - Plain database edits for rectangles and tile arrays (mosaic rows, columns and origin are settable).
; Layers are never named here: metal layers come from the technology file (layer function "metal").
; Nothing is saved; every edit stays unsaved in the cellview.

askLayoutHoleMax = 1.0        ; free islands no larger than this in x and y, inside the area: tile holes
askLayoutMaxIslands = 40      ; metal islands reported per layer
askLayoutMaxTiles = 3000      ; merged tiles reported per layer and kind
askLayoutMaxFigs = 80         ; top-level shapes / vias reported


; ---------- small helpers ----------

procedure(askLayoutNum(x) sprintf(nil "%.4f" float(x)))

procedure(askLayoutUnique(items)
  let((out) foreach(x items unless(member(x out) out = cons(x out))) reverse(out)))

procedure(askLayoutPtsBox(points)
  let((xs ys)
    xs = mapcar('car points) ys = mapcar('cadr points)
    list(list(apply('min xs) apply('min ys)) list(apply('max xs) apply('max ys)))))

; box strictly inside outer (touches no side)
procedure(askLayoutInside(b outer)
  caar(b) > caar(outer) && cadar(b) > cadar(outer) && caadr(b) < caadr(outer) && cadadr(b) < cadadr(outer))

procedure(askLayoutOverlap(a b)
  caar(a) < caadr(b) && caar(b) < caadr(a) && cadar(a) < cadadr(b) && cadar(b) < cadadr(a))

procedure(askLayoutBoxPts(b)
  list(car(b) list(caadr(b) cadar(b)) cadr(b) list(caar(b) cadadr(b))))

; the cellview a request works on: a window number (its edit cellview), a cellview, or "LIB/CELL/VIEW"
procedure(askLayoutCellView(target)
  let((p)
    cond(
      (dbobjectp(target) target)
      (integerp(target) geGetEditCellView(window(target)))
      (stringp(target)
        p = parseString(target "/")
        dbFindOpenCellView(ddGetObj(car(p)) cadr(p) caddr(p)) ||
          dbOpenCellViewByType(car(p) cadr(p) caddr(p) nil "a"))
      (t error("askLayout: no cellview for %L" target)))))

procedure(askLayoutMetalLayers(cv)
  let((tf out)
    tf = techGetTechFile(cv)
    foreach(l tf~>layers
      when(techGetLayerFunction(tf l~>name) == "metal" out = cons(l~>name out)))
    out))

procedure(askLayoutTilesJson(layer orientation limit)
  let((it x out n merged)
    merged = abeLayerMergeTiles(layer orientation)
    it = abeTileIterator(merged) n = 0
    while((x = it->next) && n < limit
      out = cons(askClaudeJsonPoints(x->bbox) out) n = n + 1)
    strcat("[" buildString(reverse(out) ", ") "]")))

procedure(askLayoutIslandsJson(layer limit)
  let((it x out n)
    it = abeIslandIterator(layer ?noHoles t) n = 0
    while((x = it->next) && n < limit
      out = cons(askClaudeJsonPoints(x) out) n = n + 1)
    strcat("[" buildString(reverse(out) ", ") "]")))


; ---------- figures near the area (top level of the cellview) ----------

procedure(askLayoutMasterName(i) sprintf(nil "%s/%s/%s" i~>libName i~>cellName i~>viewName))

; an array as a grid in the frame of the cellview being looked at. A nested array (seen through an R0,
; rotated or mirrored instance) is described by its transformed bounding box: xy = lower-left corner of the
; array, tile_bbox = (0 0 w h) of one tile, pitch and counts along x and y. origin_offset = lower-left of
; the tile master's own bounding box (to place an unrotated copy of the tile on the same grid).
procedure(askLayoutArrayJson(m @optional inst)
  let((xf bb tb quarter cols rows px py xy tile)
    xf = if(inst inst~>transform list(0:0 "R0" 1.0))
    bb = dbTransformBBox(m~>bBox xf)
    tb = dbTransformBBox(m~>master~>bBox list(0:0 cadr(xf) 1.0))
    quarter = member(cadr(xf) '("R90" "R270" "MXR90" "MYR90"))
    cols = if(quarter m~>rows m~>columns)   rows = if(quarter m~>columns m~>rows)
    px = if(quarter m~>uY m~>uX)            py = if(quarter m~>uX m~>uY)
    if(inst
      then xy = car(bb) tile = list(0:0 list(caadr(tb) - caar(tb) cadadr(tb) - cadar(tb)))
      else xy = m~>xy tile = m~>master~>bBox)
    askClaudeJsonObject(list(
      askClaudeJsonPair("name" askClaudeJsonStr(if(inst strcat(inst~>name "/" m~>name) m~>name)))
      askClaudeJsonPair("master" askClaudeJsonStr(askLayoutMasterName(m)))
      askClaudeJsonPair("xy" askClaudeJsonPoint(xy))
      askClaudeJsonPair("rows" sprintf(nil "%d" rows))
      askClaudeJsonPair("columns" sprintf(nil "%d" cols))
      askClaudeJsonPair("pitch" askClaudeJsonPoint(list(px py)))
      askClaudeJsonPair("bbox" askClaudeJsonPoints(bb))
      askClaudeJsonPair("tile_bbox" askClaudeJsonPoints(tile))
      askClaudeJsonPair("orient" askClaudeJsonStr(cadr(xf)))
      askClaudeJsonPair("origin_offset" askClaudeJsonPoint(car(m~>master~>bBox)))
      askClaudeJsonPair("inside" askClaudeJsonStr(if(inst inst~>name "")))
      askClaudeJsonPair("tile_layers" strcat("[" buildString(
        mapcar('askClaudeJsonStr remove(nil askLayoutUnique(mapcar(lambda((l) l~>layerName) m~>master~>lpps))))
        ", ") "]"))))))

procedure(askLayoutInstJson(i)
  askClaudeJsonObject(list(
    askClaudeJsonPair("name" askClaudeJsonStr(i~>name))
    askClaudeJsonPair("master" askClaudeJsonStr(askLayoutMasterName(i)))
    askClaudeJsonPair("xy" askClaudeJsonPoint(i~>xy))
    askClaudeJsonPair("orient" askClaudeJsonStr(i~>orient))
    askClaudeJsonPair("bbox" askClaudeJsonPoints(i~>bBox)))))

procedure(askLayoutViaJson(v)
  let((params)
    params = v~>viaHeader~>overrideParams
    askClaudeJsonObject(list(
      askClaudeJsonPair("via" askClaudeJsonStr(v~>viaHeader~>viaDefName))
      askClaudeJsonPair("bbox" askClaudeJsonPoints(v~>bBox))
      askClaudeJsonPair("cuts" askClaudeJsonPoint(list(
        or(cadr(assoc("cutColumns" params)) 1) or(cadr(assoc("cutRows" params)) 1))))))))

; one JSON object for every figure kind the operations return
procedure(askLayoutFigOut(f)
  cond(
    (f~>objType == "mosaic" askLayoutArrayJson(f))
    (f~>objType == "inst" askLayoutInstJson(f))
    (member(f~>objType '("stdVia" "customVia")) askLayoutViaJson(f))
    (t askClaudeFigure(f))))


; ---------- the area report ----------

; region: per metal layer with shapes in the box, the merged metal (islands), the metal as tiles with
; tile holes filled (obstacles for planning) and the free space as maximal horizontal and vertical
; tiles; plus the top-level arrays, instances, shapes and vias that touch the box.
procedure(askLayoutRegion(target box @optional layers (holeMax askLayoutHoleMax))
  let((cv outer m area outerArea out metal free holes clean solid it x bb nholes arrays insts figs vias
       solidIn cleanIn)
    cv = askLayoutCellView(target)
    unless(layers layers = askLayoutMetalLayers(cv))
    ; holes are found on a slightly larger area, so a hole cut by the border is still recognised
    m = 2.0 * holeMax
    outer = list(list(caar(box) - m cadar(box) - m) list(caadr(box) + m cadadr(box) + m))
    errset(abeDone())
    abeInit(cv)
    unwindProtect(
      progn(
        area = abeNewLayer()
        abeLayerOrPtArray(askLayoutBoxPts(box) area)
        outerArea = abeNewLayer()
        abeLayerOrPtArray(askLayoutBoxPts(outer) outerArea)
        foreach(name setof(l layers techGetLayerNum(techGetTechFile(cv) l))
          metal = abeLayerFromCellView(name ?bBox outer)
          when(metal && metal~>numTiles > 0
            free = abeNewLayer() abeLayerAndNot(outerArea metal free)
            holes = abeNewLayer() nholes = 0
            it = abeIslandIterator(free)
            while(x = it->next
              bb = askLayoutPtsBox(x)
              when(caadr(bb) - caar(bb) <= holeMax && cadadr(bb) - cadar(bb) <= holeMax
                   && askLayoutInside(bb outer)
                abeLayerOrPtArray(x holes)
                when(askLayoutOverlap(bb box) nholes = nholes + 1)))
            clean = abeNewLayer() abeLayerAndNot(free holes clean)
            solid = abeNewLayer() abeLayerOr(metal solid) abeLayerOr(holes solid)
            solidIn = abeNewLayer() abeLayerAnd(solid area solidIn)
            cleanIn = abeNewLayer() abeLayerAnd(clean area cleanIn)
            when(solidIn~>numTiles > 0
              out = cons(askClaudeJsonObject(list(
                askClaudeJsonPair("layer" askClaudeJsonStr(name))
                askClaudeJsonPair("metal_area" askLayoutNum(solidIn~>area))
                askClaudeJsonPair("holes_ignored" sprintf(nil "%d" nholes))
                askClaudeJsonPair("metal" askLayoutIslandsJson(solidIn askLayoutMaxIslands))
                askClaudeJsonPair("metal_tiles" askLayoutTilesJson(solidIn "horizontal" askLayoutMaxTiles))
                askClaudeJsonPair("free_h" askLayoutTilesJson(cleanIn "horizontal" askLayoutMaxTiles))
                askClaudeJsonPair("free_v" askLayoutTilesJson(cleanIn "vertical" askLayoutMaxTiles))))
                out)))))
      abeDone())
    foreach(i cv~>instances
      when(askLayoutOverlap(i~>bBox box)
        if(i~>objType == "mosaic"
          arrays = cons(askLayoutArrayJson(i) arrays)
          progn(
            insts = cons(askLayoutInstJson(i) insts)
            ; arrays one level down, in this cellview's frame
            when(i~>master
              foreach(m i~>master~>instances
                when(m~>objType == "mosaic" && askLayoutOverlap(dbTransformBBox(m~>bBox i~>transform) box)
                  arrays = cons(askLayoutArrayJson(m i) arrays))))))))
    foreach(f askClaudeFirst(dbGetOverlaps(cv box nil 0) 4 * askLayoutMaxFigs)
      when(dbobjectp(f)
        cond(
          (member(f~>objType '("stdVia" "customVia")) vias = cons(askLayoutViaJson(f) vias))
          ((f~>layerName && length(figs) < askLayoutMaxFigs) figs = cons(askClaudeFigure(f) figs)))))
    askClaudeJsonObject(list(
      askClaudeJsonPair("schema" askClaudeJsonStr("ask-layout-region/1"))
      askClaudeJsonPair("cellview" askClaudeJsonStr(sprintf(nil "%s/%s/%s" cv~>libName cv~>cellName cv~>viewName)))
      askClaudeJsonPair("box" askClaudeJsonPoints(box))
      askClaudeJsonPair("cell_bbox" askClaudeJsonPoints(cv~>bBox))
      askClaudeJsonPair("grid" askLayoutNum(techGetMfgGridResolution(techGetTechFile(cv))))
      askClaudeJsonPair("layers" strcat("[" buildString(reverse(out) ",\n") "]"))
      askClaudeJsonPair("arrays" strcat("[" buildString(arrays ",\n") "]"))
      askClaudeJsonPair("instances" strcat("[" buildString(insts ",\n") "]"))
      askClaudeJsonPair("shapes" strcat("[" buildString(figs ",\n") "]"))
      askClaudeJsonPair("vias" strcat("[" buildString(askClaudeFirst(vias askLayoutMaxFigs) ",\n") "]"))))))


; ---------- edit operations ----------

procedure(askLayoutFindInst(cv name)
  car(setof(i cv~>instances i~>name == name)))

procedure(askLayoutSameBox(a b)
  abs(caar(a) - caar(b)) < 0.0005 && abs(cadar(a) - cadar(b)) < 0.0005 &&
  abs(caadr(a) - caadr(b)) < 0.0005 && abs(cadadr(a) - cadadr(b)) < 0.0005)

procedure(askLayoutFindRect(cv lpp box)
  car(setof(s cv~>shapes s~>objType == "rect" && s~>layerName == car(lpp) && s~>purpose == cadr(lpp)
                          && askLayoutSameBox(s~>bBox box))))

; via rules from the technology's default constraint group (Cadence's standard name), else the first one
procedure(askLayoutViaOptions(cv)
  let((tf cg)
    tf = techGetTechFile(cv)
    cg = car(errset(cstFindConstraintGroupIn(tf "virtuosoDefaultSetup"))) ||
         car(errset(cstFindConstraintGroupIn(tf "foundry")))
    unless(cg error("no constraint group for via rules in %s" tf~>libName))
    viaGetViaOptions(cg)))

; vias only where the bottom and top metal really overlap inside the box (through every hierarchy level,
; holes in meshed metal excluded): the overlap is cut into maximal rectangles and the via engine fills each
; one it can (rule-correct cut arrays; a whole stack when the layers are apart).
procedure(askLayoutVias(cv box bottom top)
  let((opts area b t2 o it x rects made)
    opts = askLayoutViaOptions(cv)
    errset(abeDone())
    abeInit(cv)
    unwindProtect(
      progn(
        area = abeNewLayer() abeLayerOrPtArray(askLayoutBoxPts(box) area)
        b = abeLayerFromCellView(bottom ?bBox box)
        t2 = abeLayerFromCellView(top ?bBox box)
        o = abeNewLayer() abeLayerAnd(b t2 o)
        x = abeNewLayer() abeLayerAnd(o area x)
        it = abeTileIterator(abeLayerMergeTiles(x "horizontal"))
        while(r = it->next rects = cons(r->bbox rects)))
      abeDone())
    ; skip pieces that already hold a top-level via (running it twice adds nothing)
    foreach(r rects
      unless(exists(f dbGetOverlaps(cv r nil 0)
               dbobjectp(f) && member(f~>objType '("stdVia" "customVia")) && askLayoutOverlap(f~>bBox r))
        made = append(made car(errset(viaGenerateViasInArea(cv r opts ?topAndBottomLayers list(top bottom)))))))
    made))

; one operation -> list(created changed deleted) of JSON strings
;   ("rect" layer purpose box)                   new rectangle
;   ("array" name lib cell view (x y) rows cols (ux uy))   new tile array (simple mosaic)
;   ("setArray" name rows cols (x y))            resize / move an existing array
;   ("deleteInst" name)                          remove an instance or array
;   ("setRect" layer purpose oldBox newBox)      move edges of an existing top-level rectangle
;   ("deleteRect" layer purpose box)
;   ("chop" layer purpose box)                   cut a box out of every top-level shape on the layer
;   ("vias" box bottomLayer topLayer)            via engine: rule-correct vias / stack in the box
procedure(askLayoutOp(cv op)
  let((kind f m master made old)
    kind = car(op)
    cond(
      (kind == "rect"
        f = dbCreateRect(cv list(nth(1 op) nth(2 op)) nth(3 op))
        unless(f error("rect not created: %L" op))
        list(list(askLayoutFigOut(f)) nil nil))
      (kind == "array"
        when(askLayoutFindInst(cv nth(1 op)) error("an instance named %s exists" nth(1 op)))
        master = dbOpenCellViewByType(nth(2 op) nth(3 op) nth(4 op) nil "r")
        m = dbCreateSimpleMosaic(cv master nth(1 op) nth(5 op) "R0" nth(6 op) nth(7 op)
              cadr(nth(8 op)) car(nth(8 op)))
        unless(m error("array not created: %L" op))
        list(list(askLayoutFigOut(m)) nil nil))
      (kind == "setArray"
        m = askLayoutFindInst(cv nth(1 op))
        unless(m && m~>objType == "mosaic" error("no array %s" nth(1 op)))
        m~>rows = nth(2 op) m~>columns = nth(3 op) m~>xy = nth(4 op)
        list(nil list(askLayoutFigOut(m)) nil))
      (kind == "deleteInst"
        m = askLayoutFindInst(cv nth(1 op))
        unless(m error("no instance %s" nth(1 op)))
        old = askLayoutFigOut(m) dbDeleteObject(m)
        list(nil nil list(old)))
      (kind == "setRect"
        f = askLayoutFindRect(cv list(nth(1 op) nth(2 op)) nth(3 op))
        unless(f error("no %s/%s rectangle at %L" nth(1 op) nth(2 op) nth(3 op)))
        f~>bBox = nth(4 op)
        list(nil list(askLayoutFigOut(f)) nil))
      (kind == "deleteRect"
        f = askLayoutFindRect(cv list(nth(1 op) nth(2 op)) nth(3 op))
        unless(f error("no %s/%s rectangle at %L" nth(1 op) nth(2 op) nth(3 op)))
        old = askLayoutFigOut(f) dbDeleteObject(f)
        list(nil nil list(old)))
      (kind == "chop"
        made = nil old = nil
        foreach(s dbGetOverlaps(cv nth(3 op) list(nth(1 op) nth(2 op)) 0)
          when(dbobjectp(s) && member(s~>objType '("rect" "polygon" "path"))
            old = cons(askLayoutFigOut(s) old)
            made = append(made car(errset(leChopShape(s askLayoutBoxPts(nth(3 op)) t))))))
        list(mapcar('askLayoutFigOut setof(s made dbobjectp(s))) nil old))
      (kind == "vias"
        made = askLayoutVias(cv nth(1 op) nth(2 op) nth(3 op))
        list(mapcar('askLayoutFigOut setof(v made dbobjectp(v))) nil nil))
      (t error("unknown operation %L" kind)))))

; apply every operation in order; an error stops at that operation (earlier ones stay, unsaved)
procedure(askLayoutApply(target ops)
  let((cv results r status message)
    cv = askLayoutCellView(target)
    status = "ok"
    foreach(op ops
      when(status == "ok"
        r = errset(askLayoutOp(cv op))
        if(r
          results = cons(askClaudeJsonObject(list(
            askClaudeJsonPair("op" askClaudeJsonStr(car(op)))
            askClaudeJsonPair("created" strcat("[" buildString(car(car(r)) ", ") "]"))
            askClaudeJsonPair("changed" strcat("[" buildString(cadr(car(r)) ", ") "]"))
            askClaudeJsonPair("deleted" strcat("[" buildString(caddr(car(r)) ", ") "]")))) results)
          progn(
            status = "error"
            message = sprintf(nil "%L" car(errset.errset))
            results = cons(askClaudeJsonObject(list(
              askClaudeJsonPair("op" askClaudeJsonStr(car(op)))
              askClaudeJsonPair("error" askClaudeJsonStr(message)))) results)))))
    when(integerp(target) && windowp(window(target)) hiRedraw(window(target)))
    askClaudeJsonObject(list(
      askClaudeJsonPair("schema" askClaudeJsonStr("ask-layout-apply/1"))
      askClaudeJsonPair("cellview" askClaudeJsonStr(sprintf(nil "%s/%s/%s" cv~>libName cv~>cellName cv~>viewName)))
      askClaudeJsonPair("status" askClaudeJsonStr(status))
      askClaudeJsonPair("unsaved_edits" if(cv~>modifiedButNotSaved "true" "false"))
      askClaudeJsonPair("results" strcat("[" buildString(reverse(results) ",\n") "]"))))))
