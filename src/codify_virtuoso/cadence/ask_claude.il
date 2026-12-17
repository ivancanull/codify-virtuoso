; Ask Claude: human-in-the-loop requests from a Virtuoso layout window.
;
; F9 (or menu "Claude > Ask Claude...") in a layout window opens a non-blocking note dialog.
; Send writes one request JSON (cell, view, edit-in-place cell, visible box, selected
; objects, note) to askClaudeInbox, then runs askClaudeSendCommand in the background
; (`codify ask send`), which delivers a short message to the attached Claude Code session
; through its local messaging socket. Without an attached session the request waits in the
; inbox. Claude acts on it and replies in its own chat; the request file is temporary
; (deleted once handled, not numbered or archived). Claude may point at geometry with
; highlight sets (askClaudeShow); they live only in the window and askClaudeClear removes them.
;
; Codify (cadence/ask.py, `codify ask load`, [ask] in project.toml) loads this file and calls
; askClaudeInstall(inbox bindKey sendCommand); loading and installing again is harmless.

askClaudeMaxObjects = 400
unless(boundp('askClaudeSets) && tablep(askClaudeSets)
  askClaudeSets = makeTable("askClaudeSets" nil))


; ---------- JSON writing ----------

procedure(askClaudeJsonStr(value)
  let((s out c)
    s = if(stringp(value) value sprintf(nil "%L" value))
    out = nil
    for(i 1 strlen(s)
      c = substring(s i 1)
      cond(
        (c == "\"" out = cons("\\\"" out))
        (c == "\\" out = cons("\\\\" out))
        (c == "\n" out = cons("\\n" out))
        (c == "\t" out = cons("\\t" out))
        (t out = cons(c out))))
    strcat("\"" buildString(reverse(out) "") "\"")))

procedure(askClaudeJsonPoint(pt)
  sprintf(nil "[%.4f, %.4f]" float(car(pt)) float(cadr(pt))))

procedure(askClaudeJsonPoints(points)
  strcat("[" buildString(mapcar('askClaudeJsonPoint points) ", ") "]"))

procedure(askClaudeJsonPair(key value)
  strcat(askClaudeJsonStr(key) ": " value))

procedure(askClaudeJsonObject(pairs)
  strcat("{" buildString(remove(nil pairs) ", ") "}"))


; ---------- one selected object ----------

procedure(askClaudeFigure(fig)
  let((type pairs)
    type = fig~>objType
    pairs = list(askClaudeJsonPair("type" askClaudeJsonStr(type)))
    when(fig~>layerName
      pairs = append(pairs list(
        askClaudeJsonPair("layer" askClaudeJsonStr(fig~>layerName))
        askClaudeJsonPair("purpose" askClaudeJsonStr(fig~>purpose)))))
    when(fig~>bBox
      pairs = append1(pairs askClaudeJsonPair("bbox" askClaudeJsonPoints(fig~>bBox))))
    when(member(type '("polygon" "path" "line" "pathSeg"))
      when(fig~>points
        pairs = append1(pairs askClaudeJsonPair("points" askClaudeJsonPoints(fig~>points)))))
    when(type == "path"
      pairs = append1(pairs askClaudeJsonPair("width" sprintf(nil "%.4f" float(fig~>width)))))
    when(type == "pathSeg"
      pairs = append(pairs list(
        askClaudeJsonPair("width" sprintf(nil "%.4f" float(fig~>width)))
        askClaudeJsonPair("begin" askClaudeJsonPoint(fig~>beginPt))
        askClaudeJsonPair("end" askClaudeJsonPoint(fig~>endPt)))))
    when(member(type '("label" "textDisplay"))
      pairs = append1(pairs askClaudeJsonPair("text" askClaudeJsonStr(fig~>theLabel || fig~>text || ""))))
    when(member(type '("inst" "mosaic"))
      pairs = append(pairs list(
        askClaudeJsonPair("name" askClaudeJsonStr(fig~>name))
        askClaudeJsonPair("master" askClaudeJsonStr(
          sprintf(nil "%s/%s/%s" fig~>libName fig~>cellName fig~>viewName)))
        askClaudeJsonPair("xy" askClaudeJsonPoint(fig~>xy))
        askClaudeJsonPair("orient" askClaudeJsonStr(fig~>orient)))))
    when(member(type '("stdVia" "customVia"))
      pairs = append(pairs list(
        askClaudeJsonPair("via" askClaudeJsonStr(fig~>viaHeader~>viaDefName))
        askClaudeJsonPair("xy" askClaudeJsonPoint(fig~>origin)))))
    when(fig~>net
      pairs = append1(pairs askClaudeJsonPair("net" askClaudeJsonStr(fig~>net~>name))))
    when(fig~>pin
      pairs = append1(pairs askClaudeJsonPair("pin" askClaudeJsonStr(fig~>pin~>term~>name))))
    askClaudeJsonObject(pairs)))


; ---------- request ----------

procedure(askClaudeWindowNumber(win)
  atoi(cadr(parseString(sprintf(nil "%L" win) ":"))))

procedure(askClaudeNewId()
  ; temporary file name only: time of day plus a random tag, never a sequence
  sprintf(nil "%s_%05d" buildString(parseString(nth(2 parseString(getCurrentTime() " ")) ":") "")
    random(100000)))

procedure(askClaudeFirst(items count)
  let((out)
    while(items && count > 0
      out = cons(car(items) out)
      items = cdr(items)
      count = count - 1)
    reverse(out)))

; ---------- what is under the cursor ----------

askClaudeMaxHits = 12
askClaudeHitDepth = 20

; one hit: (area json); r is a dbGetTrueOverlaps element: a figure, or (inst r') for a hit inside inst
procedure(askClaudeHitWalk(r names xf master)
  let((inst fig box pairs)
    cond(
      ; inside a mosaic (tile transform not known here) or a via: report the mosaic / via itself
      (listp(r) && dbobjectp(car(r)) && car(r)~>objType != "inst"
        askClaudeHitWalk(car(r) names xf master))
      (listp(r)
        inst = car(r)
        askClaudeHitWalk(cadr(r) append1(names inst~>name)
          car(errset(dbConcatTransform(inst~>transform xf)) || list(xf))
          sprintf(nil "%s/%s/%s" inst~>libName inst~>cellName inst~>viewName)))
      (dbobjectp(r)
        fig = r
        when(member(fig~>objType '("inst" "mosaic"))
          names = append1(names fig~>name)
          master = sprintf(nil "%s/%s/%s" fig~>libName fig~>cellName fig~>viewName))
        box = dbTransformBBox(fig~>bBox xf)
        pairs = list(
          askClaudeJsonPair("path" askClaudeJsonStr(buildString(names "/")))
          askClaudeJsonPair("master" askClaudeJsonStr(master || ""))
          askClaudeJsonPair("type" askClaudeJsonStr(fig~>objType)))
        when(fig~>layerName
          pairs = append(pairs list(
            askClaudeJsonPair("layer" askClaudeJsonStr(fig~>layerName))
            askClaudeJsonPair("purpose" askClaudeJsonStr(fig~>purpose)))))
        pairs = append1(pairs askClaudeJsonPair("bbox" askClaudeJsonPoints(box)))
        when(fig~>net
          pairs = append1(pairs askClaudeJsonPair("net" askClaudeJsonStr(fig~>net~>name))))
        list(list((caadr(box) - caar(box)) * (cadadr(box) - cadar(box)) askClaudeJsonObject(pairs)))))))

; figures at a top-level point, all hierarchy levels, smallest first (the most specific shape leads)
procedure(askClaudeHits(cv pt)
  let((hits)
    foreach(r car(errset(dbGetTrueOverlaps(cv list(pt pt) t list(0 askClaudeHitDepth))))
      hits = append(hits askClaudeHitWalk(r nil list(0:0 "R0" 1.0) nil)))
    hits = sort(hits lambda((a b) car(a) < car(b)))
    mapcar('cadr askClaudeFirst(hits askClaudeMaxHits))))

procedure(askClaudeCursorJson(win point)
  if(point
    askClaudeJsonObject(list(
      askClaudeJsonPair("top" askClaudeJsonPoint(point))
      askClaudeJsonPair("edit" askClaudeJsonPoint(
        car(errset(geWindowToEditPoint(win point))) || point))))
    "null"))

; geometry report of the area around the cursor (ask_layout.il), computed when the request is sent;
; "null" when the layout tools are not loaded or anything goes wrong (F9 must never fail because of it)
unless(boundp('askClaudeLookRadius) askClaudeLookRadius = 12.0)
procedure(askClaudeLookJson(win point)
  let((edit p r)
    edit = car(errset(geWindowToEditPoint(win point))) || point
    r = askClaudeLookRadius
    p = when(fboundp('askLayoutRegion) && askClaudeLookRadius > 0
          car(errset(askLayoutRegion(geGetEditCellView(win)
            list(list(car(edit) - r cadr(edit) - r) list(car(edit) + r cadr(edit) + r))))))
    p || "null"))

procedure(askClaudeRequestJson(id win note @optional point)
  let((top edit selection objects cvName)
    top = geGetWindowCellView(win)
    edit = geGetEditCellView(win)
    selection = geGetSelSet(win)
    objects = mapcar('askClaudeFigure askClaudeFirst(selection askClaudeMaxObjects))
    cvName = lambda((cv) sprintf(nil "%s/%s/%s" cv~>libName cv~>cellName cv~>viewName))
    askClaudeJsonObject(list(
      askClaudeJsonPair("schema" askClaudeJsonStr("ask-claude-request/1"))
      askClaudeJsonPair("id" askClaudeJsonStr(id))
      askClaudeJsonPair("time" askClaudeJsonStr(getCurrentTime()))
      askClaudeJsonPair("window" sprintf(nil "%d" askClaudeWindowNumber(win)))
      askClaudeJsonPair("library" askClaudeJsonStr(top~>libName))
      askClaudeJsonPair("cell" askClaudeJsonStr(top~>cellName))
      askClaudeJsonPair("view" askClaudeJsonStr(top~>viewName))
      askClaudeJsonPair("mode" askClaudeJsonStr(top~>mode))
      askClaudeJsonPair("unsaved_edits" if(top~>modifiedButNotSaved "true" "false"))
      askClaudeJsonPair("edit_cellview" askClaudeJsonStr(funcall(cvName edit)))
      askClaudeJsonPair("edit_in_place" if(edit != top "true" "false"))
      askClaudeJsonPair("visible_box" askClaudeJsonPoints(hiGetViewBBox(win)))
      askClaudeJsonPair("cursor" askClaudeCursorJson(win point))
      askClaudeJsonPair("under_cursor"
        if(point strcat("[" buildString(askClaudeHits(top point) ",\n  ") "]") "[]"))
      askClaudeJsonPair("look" if(point askClaudeLookJson(win point) "null"))
      askClaudeJsonPair("selected_count" sprintf(nil "%d" length(selection)))
      askClaudeJsonPair("selected" strcat("[" buildString(objects ",\n  ") "]"))
      askClaudeJsonPair("note" askClaudeJsonStr(note))))))

procedure(askClaudeSend(win note @optional point)
  let((id inbox part final port)
    id = askClaudeNewId()
    inbox = askClaudeInbox
    unless(isDir(inbox) createDirHier(inbox))
    part = sprintf(nil "%s/%s.part" inbox id)
    final = sprintf(nil "%s/%s.json" inbox id)
    port = outfile(part "w")
    unless(port error("Ask Claude: cannot write %s" part))
    fprintf(port "%s\n" askClaudeRequestJson(id win note point))
    close(port)
    ; rename so the watcher only ever sees complete requests
    system(sprintf(nil "mv -f '%s' '%s'" part final))
    if(askClaudeSendCommand
      ipcBeginProcess(sprintf(nil "%s '%s'" askClaudeSendCommand final) "" nil nil 'askClaudeSendDone)
      printf("Ask Claude: request saved; no send command installed\n"))
    id))

; exit status of `codify ask send`: 0 delivered, 3 no attached session (request kept)
procedure(askClaudeSendDone(_child status)
  cond(
    (status == 0 printf("Ask Claude: delivered to Claude\n"))
    (status == 3 printf("Ask Claude: no Claude session attached; the request waits in the inbox\n"))
    (t printf("Ask Claude: delivery failed (exit %L); the request waits in the inbox\n" status))))


; ---------- note dialog (non-blocking, so the Bridge stays usable) ----------

procedure(askClaudeFormOk(form)
  let((win note)
    win = form->askClaudeWindow
    note = form->askClaudeNote->value
    if(windowp(win) && geGetWindowCellView(win)
      askClaudeSend(win note form->askClaudePoint)
      printf("Ask Claude: the layout window is gone; nothing sent\n"))))

; point: the cursor position (top-level coordinates) when the key was pressed; the key passes
; hiGetCommandPoint(), the menu passes nothing (no cursor point then)
procedure(askClaudeAsk(@optional (win hiGetCurrentWindow()) point)
  let((form)
    unless(windowp(win) && geGetWindowCellView(win)
      error("Ask Claude: run it from a layout window"))
    unless(listp(point) && numberp(car(point)) && numberp(cadr(point)) point = nil)
    form = hiCreateAppForm(
      ?name gensym('askClaudeForm)
      ?formTitle sprintf(nil "Ask Claude - %s %s (%d selected%s)"
        geGetWindowCellView(win)~>cellName geGetWindowCellView(win)~>viewName
        length(geGetSelSet(win))
        if(point sprintf(nil ", at %.3f %.3f" car(point) cadr(point)) ""))
      ?fields list(
        list(hiCreateMLTextField(?name 'askClaudeNote ?prompt "Note" ?value ""
          ?hasHorizontalScrollbar nil) 0:0 520:140 60))
      ?callback 'askClaudeFormOk
      ?buttonLayout 'OKCancel
      ?dontBlock t)
    form->askClaudeWindow = win
    form->askClaudePoint = point
    hiDisplayForm(form)
    t))


; ---------- answers: highlights in the window ----------

; severity -> highlight layer purpose (colours from the display resource file)
askClaudeSeverityLpp = list(
  list("info" list("y4" "drawing"))     ; cyan
  list("warn" list("y0" "drawing"))     ; yellow
  list("error" list("y1" "drawing"))    ; red
  list("ok" list("y2" "drawing")))      ; green

procedure(askClaudeClear(@optional (win hiGetCurrentWindow()))
  let((number)
    number = askClaudeWindowNumber(win)
    foreach(hs askClaudeSets[number] when(hs geDeleteHilightSet(hs)))
    askClaudeSets[number] = nil
    t))

procedure(askClaudeSet(win severity)
  let((number lpp hs)
    number = askClaudeWindowNumber(win)
    lpp = cadr(assoc(severity askClaudeSeverityLpp)) || list("y0" "drawing")
    hs = geCreateWindowHilightSet(win lpp)
    hs->enable = t
    askClaudeSets[number] = cons(hs askClaudeSets[number])
    hs))

; items: list of (severity kind coordinates label)
;   kind "box"     coordinates ((x1 y1) (x2 y2))
;   kind "polygon" coordinates ((x y) ...)
;   kind "line"    coordinates ((x y) ...)
;   kind "point"   coordinates (x y)  -> small cross scaled to the visible box
; height: label text height in um
procedure(askClaudeShow(winNumber items @optional (height 1.0))
  let((win hs kind coords label size box)
    win = window(winNumber)
    unless(windowp(win) error("Ask Claude: no window %d" winNumber))
    askClaudeClear(win)
    box = hiGetViewBBox(win)
    size = 0.015 * max(caadr(box) - caar(box) cadadr(box) - cadar(box))
    foreach(item items
      hs = askClaudeSet(win car(item))
      kind = cadr(item)
      coords = caddr(item)
      label = cadddr(item)
      cond(
        (kind == "box" geAddHilightRectangle(hs coords))
        (kind == "polygon" geAddHilightPolygon(hs coords))
        (kind == "line" geAddHilightLine(hs coords))
        (kind == "point"
          geAddHilightLine(hs list(list(car(coords) - size cadr(coords))
                                    list(car(coords) + size cadr(coords))))
          geAddHilightLine(hs list(list(car(coords) cadr(coords) - size)
                                    list(car(coords) cadr(coords) + size))))
        (t error("Ask Claude: unknown item kind %L" kind)))
      when(label && label != ""
        geAddHilightLabel(hs
          if(kind == "point" coords if(kind == "box" cadr(coords) car(coords)))
          label "lowerLeft" "R0" "stick" height nil)))
    length(items)))

; ---------- menu and key ----------

procedure(askClaudeMenu()
  unless(boundp('askClaudePulldown) && askClaudePulldown
    askClaudePulldown = hiCreatePulldownMenu('askClaudePulldown "Claude"
      list(
        hiCreateMenuItem(?name 'askClaudeAskItem ?itemText "Ask Claude..."
          ?callback "askClaudeAsk()")
        hiCreateMenuItem(?name 'askClaudeClearItem ?itemText "Clear Claude highlights"
          ?callback "askClaudeClear()"))))
  askClaudePulldown)

procedure(askClaudeMenuTrigger(_args)
  list(askClaudeMenu()))

procedure(askClaudeInstall(inbox bindKey sendCommand)
  let((info added)
    askClaudeInbox = inbox
    askClaudeSendCommand = sendCommand
    askClaudeBindKey = bindKey
    info = deGetAppInfo("maskLayout")
    unless(member('askClaudeMenuTrigger info->userMenuTrigList)
      deRegUserTriggers("maskLayout" nil 'askClaudeMenuTrigger nil))
    added = 0
    foreach(win hiGetWindowList()
      when(geGetWindowCellView(win) && geGetWindowCellView(win)~>cellViewType == "maskLayout"
           && !member('askClaudePulldown hiGetBannerMenus(win))
        when(errset(hiInsertBannerMenu(win askClaudeMenu() length(hiGetBannerMenus(win))))
          added = added + 1)))
    hiSetBindKey("Layout" askClaudeBindKey "askClaudeAsk(hiGetCurrentWindow() hiGetCommandPoint())")
    sprintf(nil "installed|%d|%s|%s" added askClaudeBindKey askClaudeInbox)))
