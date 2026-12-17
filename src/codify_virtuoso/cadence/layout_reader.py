"""Read the evaluated layout PCell of PDK devices without writing OA state.

Each device is placed in a scratch layout cellview opened in mode "s" (never
saved) in an explicit library attached to the PDK technology, read, and then
purged. The reader records the instance box, terminals with their pin figures,
the flattened shapes of the evaluated submaster in the instance frame, the
submaster parameters, and the base-cell CDF parameters.

A PCell that refuses to evaluate usually still returns a submaster that holds
only warning shapes on a marker layer; ``evaluation_status`` reports such a
device as "refused" instead of treating its markers as device geometry.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from virtuoso_bridge.virtuoso.ops import q
from virtuoso_bridge.virtuoso.skill_output import is_single_complete_skill_list, parse_sexpr

from .device_reader import require_identifier
from .maestro_design_point import same_value

LAYOUT_VIEW = "layout"
DEFAULT_INSTANCE_NAME = "codify_layout_probe"
DEFAULT_MARKER_LAYER = "marker"
PARAMETER_TYPES = ("string", "float", "int", "boolean")


# ---------------------------------------------------------------- SKILL text


def preflight_skill(*, pdk_library: str, scratch_library: str, scratch_cell: str) -> str:
    """Identity facts checked once before any device is placed; reads only."""
    pdk_library = require_identifier(pdk_library, "PDK library")
    scratch_library = require_identifier(scratch_library, "scratch library")
    scratch_cell = require_identifier(scratch_cell, "scratch cell")
    return f'''let((cdPdk cdScr cdOpen)
  cdPdk = ddGetObj({q(pdk_library)})
  cdScr = ddGetObj({q(scratch_library)})
  cdOpen = when(cdScr dbFindOpenCellView(cdScr {q(scratch_cell)} {q(LAYOUT_VIEW)}))
  list(
    if(cdPdk "ok" "missing")
    if(cdScr "ok" "missing")
    when(cdScr techGetTechLibName(cdScr))
    if(cdScr && member({q(scratch_cell)} cdScr~>cells~>name) "exists" "absent")
    if(cdOpen cdOpen~>mode "closed")
    when(cdPdk setof(cdCell cdPdk~>cells member({q(LAYOUT_VIEW)} cdCell~>views~>name))~>name)))'''


def cdf_parameters_skill(library: str, cell: str) -> str:
    """Base-cell CDF parameter metadata; values are printed with %L so strings stay quoted."""
    library = require_identifier(library, "library")
    cell = require_identifier(cell, "cell")
    return f'''let((cdCdf)
  cdCdf = cdfGetBaseCellCDF(ddGetObj({q(library)} {q(cell)}))
  if(!cdCdf then list("no_cdf" nil)
    else list("ok" mapcar(lambda((cdPar)
      list(cdPar~>name cdPar~>prompt cdPar~>paramType
           sprintf(nil "%L" cdPar~>defValue) cdPar~>units))
      cdCdf~>parameters))))'''


def _boolean(value: Any) -> bool | None:
    """A PCell boolean as Python bool: true/false, or the strings TRUE/FALSE PCells store."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.upper() in {"TRUE", "FALSE"}:
        return value.upper() == "TRUE"
    return None


def _parameter_literal(value: Any, kind: str) -> str:
    if kind == "string":
        return q(str(value))
    if kind == "boolean":
        flag = _boolean(value)
        if flag is None:
            raise ValueError(f"boolean PCell parameter needs true or false, got {value!r}")
        return "t" if flag else "nil"
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{kind} PCell parameter needs a number, got {value!r}")
    if kind == "int":
        if float(value) != int(value):
            raise ValueError(f"int PCell parameter needs an integer, got {value!r}")
        return str(int(value))
    return repr(float(value))


def parameter_list_skill(values: Mapping[str, Any], types: Mapping[str, str]) -> str:
    """SKILL parameter list for dbCreateParamInstByMasterName; every name must have a known type."""
    if not values:
        return "nil"
    items = []
    for name, value in values.items():
        require_identifier(name, "PCell parameter")
        kind = types.get(name)
        if kind not in PARAMETER_TYPES:
            raise ValueError(f"PCell parameter {name!r} has no settable type (observed {kind!r})")
        items.append(f"list({q(name)} {q(kind)} {_parameter_literal(value, kind)})")
    return "list(" + " ".join(items) + ")"


def device_layout_skill(
    *,
    pdk_library: str,
    cell: str,
    scratch_library: str,
    scratch_cell: str,
    parameters: str = "nil",
    instance_name: str = DEFAULT_INSTANCE_NAME,
) -> str:
    """Place one PCell in an unsaved scratch cellview, read it flat, and purge the cellview.

    ``parameters`` is SKILL text from ``parameter_list_skill``. The scratch
    cellview is opened in mode "s" and purged in every outcome; it is never
    saved. A leftover scratch cellview of the same name is purged only when it
    is itself a scratch ("s") cellview.
    """
    pdk_library = require_identifier(pdk_library, "PDK library")
    cell = require_identifier(cell, "cell")
    scratch_library = require_identifier(scratch_library, "scratch library")
    scratch_cell = require_identifier(scratch_cell, "scratch cell")
    instance_name = require_identifier(instance_name, "instance name")
    return f'''let((cdLib cdOld cdCv cdInst cdMaster cdShapes cdRow cdWalk cdRec cdErr cdOut)
  cdLib = ddGetObj({q(scratch_library)})
  cdOld = when(cdLib dbFindOpenCellView(cdLib {q(scratch_cell)} {q(LAYOUT_VIEW)}))
  cond(
    (!cdLib list("scratch_library_missing"))
    (member({q(scratch_cell)} cdLib~>cells~>name) list("scratch_cell_exists"))
    (cdOld && cdOld~>mode != "s" list("scratch_cellview_open" cdOld~>mode))
    (t
      when(cdOld dbPurge(cdOld))
      cdCv = dbOpenCellViewByType({q(scratch_library)} {q(scratch_cell)} {q(LAYOUT_VIEW)} "maskLayout" "s")
      if(!cdCv then list("scratch_open_failed")
      else
        cdRow = lambda((shp xf depth)
          let((kind)
            kind = shp~>objType
            cond(
              (kind == "rect"
                list(kind shp~>layerName shp~>purpose depth dbTransformBBox(shp~>bBox xf)))
              (kind == "polygon"
                list(kind shp~>layerName shp~>purpose depth
                  mapcar(lambda((pt) dbTransformPoint(pt xf)) shp~>points)))
              (kind == "path"
                list(kind shp~>layerName shp~>purpose depth
                  mapcar(lambda((pt) dbTransformPoint(pt xf)) shp~>points)
                  shp~>width shp~>pathStyle))
              (kind == "pathSeg"
                list(kind shp~>layerName shp~>purpose depth
                  list(dbTransformPoint(shp~>beginPt xf) dbTransformPoint(shp~>endPt xf))
                  shp~>width))
              (kind == "label"
                list(kind shp~>layerName shp~>purpose depth
                  dbTransformPoint(shp~>xy xf) shp~>theLabel))
              (t
                list(kind shp~>layerName shp~>purpose depth dbTransformBBox(shp~>bBox xf))))))
        cdWalk = lambda((mst xf depth)
          foreach(shp mst~>shapes
            cdShapes = cons(funcall(cdRow shp xf depth) cdShapes))
          foreach(via mst~>vias
            cdShapes = cons(list("via" via~>viaHeader~>viaDefName "" depth
              dbTransformBBox(via~>bBox xf)) cdShapes)
            when(via~>viaHeader~>master
              funcall(cdWalk via~>viaHeader~>master
                dbConcatTransform(list(via~>origin via~>orient 1.0) xf) depth + 1)))
          ; ~>instances also lists mosaics, which carry no transform; they are walked below.
          foreach(sub setof(item mst~>instances item~>objType != "mosaic")
            funcall(cdWalk sub~>master dbConcatTransform(sub~>transform xf) depth + 1))
          ; A simple mosaic steps its elements in its own oriented frame: the element offset
          ; (col*uX, row*uY) is applied first, then the mosaic origin and orientation.
          foreach(mos mst~>mosaics
            for(row 0 mos~>rows - 1
              for(col 0 mos~>columns - 1
                funcall(cdWalk mos~>master
                  dbConcatTransform(
                    dbConcatTransform(list((col * mos~>uX):(row * mos~>uY) "R0" 1.0)
                      list(mos~>xy car(mos~>tileArray) || "R0" 1.0))
                    xf)
                  depth + 1)))))
        cdRec = errset(
          progn(
            cdInst = dbCreateParamInstByMasterName(cdCv {q(pdk_library)} {q(cell)} {q(LAYOUT_VIEW)}
              {q(instance_name)} 0:0 "R0" 1 {parameters})
            if(!cdInst then list("instance_failed")
            else
              cdMaster = cdInst~>master
              cdShapes = nil
              funcall(cdWalk cdMaster list(0:0 "R0" 1.0) 0)
              list("ok"
                cdInst~>bBox
                cdMaster~>cellName
                mapcar(lambda((par) list(par~>name par~>valueType sprintf(nil "%L" par~>value)))
                  cdMaster~>parameters~>value)
                mapcar(lambda((term)
                  list(term~>name term~>direction
                    mapcar(lambda((pin)
                      let((fig)
                        fig = pin~>fig
                        if(fig
                          list(pin~>name fig~>objType fig~>layerName fig~>purpose fig~>bBox)
                          list(pin~>name nil nil nil nil))))
                      term~>pins)))
                  cdMaster~>terminals)
                reverse(cdShapes))))
          nil)
        cdErr = errset.errset
        dbPurge(cdCv)
        cdOut = if(cdRec car(cdRec) list("skill_error" sprintf(nil "%L" cdErr)))
        cdOut))))'''


# ---------------------------------------------------------------- parsing


def _record(raw: str, operation: str) -> list[Any]:
    text = (raw or "").strip()
    if not is_single_complete_skill_list(text):
        raise ValueError(f"{operation} returned malformed SKILL output: {text[:200]!r}")
    record = parse_sexpr(text)
    if not isinstance(record, list):
        raise ValueError(f"{operation} returned malformed SKILL output")
    return record


def _point(value: Any) -> list[float]:
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError(f"malformed point: {value!r}")
    return [float(value[0]), float(value[1])]


def _box(value: Any) -> list[list[float]]:
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError(f"malformed box: {value!r}")
    return [_point(value[0]), _point(value[1])]


def decode_value(text: Any) -> Any:
    """Decode a SKILL %L print: a quoted string, a number, nil/t, or other text kept as written."""
    if text is None:
        return None
    text = str(text).strip()
    if len(text) >= 2 and text.startswith('"') and text.endswith('"'):
        return text[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    if text == "nil":
        return None
    if text == "t":
        return True
    try:
        return int(text)
    except ValueError:
        pass
    try:
        return float(text)
    except ValueError:
        return text


def parse_preflight(raw: str) -> dict[str, Any]:
    record = _record(raw, "layout preflight")
    if len(record) != 6:
        raise ValueError("layout preflight must return six fields")
    pdk, scratch, technology, scratch_cell, scratch_open, layout_cells = record
    return {
        "pdk_library": pdk,
        "scratch_library": scratch,
        "scratch_technology": technology,
        "scratch_cell_on_disk": scratch_cell,
        "scratch_cellview_open": scratch_open,
        "layout_cells": sorted(str(cell) for cell in layout_cells or []),
    }


def parse_cdf_parameters(raw: str) -> dict[str, Any]:
    record = _record(raw, "CDF read")
    if len(record) != 2 or record[0] not in {"ok", "no_cdf"}:
        raise ValueError("CDF read returned malformed output")
    if record[0] == "no_cdf":
        return {"status": "no_cdf", "parameters": []}
    parameters = []
    for row in record[1] or []:
        if not isinstance(row, list) or len(row) != 5:
            raise ValueError(f"malformed CDF parameter row: {row!r}")
        name, prompt, kind, default, units = row
        parameters.append({
            "name": str(name),
            "prompt": prompt,
            "type": kind,
            "default": decode_value(default),
            "units": units,
        })
    return {"status": "ok", "parameters": parameters}


def _shape(row: Any) -> dict[str, Any]:
    if not isinstance(row, list) or len(row) < 5:
        raise ValueError(f"malformed shape row: {row!r}")
    kind, layer, purpose, depth, geometry = row[:5]
    shape: dict[str, Any] = {"kind": kind, "layer": layer, "purpose": purpose, "depth": int(depth)}
    if kind == "polygon":
        shape["points"] = [_point(point) for point in geometry]
    elif kind == "path":
        shape["points"] = [_point(point) for point in geometry]
        shape["width"] = float(row[5])
        shape["style"] = row[6] if len(row) > 6 else None
    elif kind == "pathSeg":
        shape["points"] = [_point(point) for point in geometry]
        shape["width"] = float(row[5])
    elif kind == "label":
        shape["at"] = _point(geometry)
        shape["text"] = row[5] if len(row) > 5 else None
    else:
        shape["box"] = _box(geometry)
    return shape


def _terminal(row: Any) -> dict[str, Any]:
    if not isinstance(row, list) or len(row) != 3:
        raise ValueError(f"malformed terminal row: {row!r}")
    name, direction, pins = row
    figures = []
    for pin in pins or []:
        pin_name, kind, layer, purpose, box = pin
        figures.append({
            "pin": pin_name,
            "kind": kind,
            "layer": layer,
            "purpose": purpose,
            "box": _box(box) if box is not None else None,
        })
    return {"name": str(name), "direction": direction, "pins": figures}


def parse_device_layout(raw: str) -> dict[str, Any]:
    """Decode one device read; a non-"ok" head is kept as a failed read with its detail."""
    record = _record(raw, "layout PCell read")
    if not record or not isinstance(record[0], str):
        raise ValueError("layout PCell read returned malformed output")
    head = record[0]
    if head != "ok":
        return {"read": head, "detail": [str(item) for item in record[1:]]}
    if len(record) != 6:
        raise ValueError("layout PCell read must return six fields")
    _, bbox, submaster, parameters, terminals, shapes = record
    return {
        "read": "ok",
        "bbox": _box(bbox),
        "submaster_cell": submaster,
        "parameters": [
            {"name": str(name), "type": kind, "value": decode_value(value)}
            for name, kind, value in (parameters or [])
        ],
        "terminals": [_terminal(row) for row in terminals or []],
        "shapes": [_shape(row) for row in shapes or []],
    }


# ---------------------------------------------------------------- interpretation


def evaluation_status(shapes: Sequence[Mapping[str, Any]], *, marker_layer: str = DEFAULT_MARKER_LAYER) -> dict[str, Any]:
    """Evaluated; empty when nothing is drawn; refused when a label sits on the marker layer or
    only marker shapes and labels were drawn (the label texts are the PCell's messages)."""
    marker = marker_layer.lower()
    on_marker = [shape for shape in shapes if str(shape.get("layer", "")).lower() == marker]
    marker_labels = [str(shape.get("text")) for shape in on_marker if shape.get("kind") == "label"]
    drawn = [
        shape for shape in shapes
        if str(shape.get("layer", "")).lower() != marker and shape.get("kind") != "label"
    ]
    if not shapes:
        return {"status": "empty", "reason": "no_shapes", "messages": []}
    if marker_labels:
        return {"status": "refused", "reason": "label_on_marker_layer", "messages": marker_labels}
    if not drawn:
        labels = [str(shape.get("text")) for shape in shapes if shape.get("kind") == "label"]
        return {"status": "refused", "reason": "no_non_marker_shapes", "messages": labels}
    return {"status": "evaluated", "reason": None, "messages": []}


def group_shapes(shapes: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Shapes grouped per layer-purpose pair, pairs sorted, shape order kept."""
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for shape in shapes:
        key = (str(shape.get("layer")), str(shape.get("purpose")))
        item = {name: value for name, value in shape.items() if name not in {"layer", "purpose"}}
        groups.setdefault(key, []).append(item)
    return [
        {"layer": layer, "purpose": purpose, "shapes": groups[(layer, purpose)]}
        for layer, purpose in sorted(groups)
    ]


def cdf_default_check(
    cdf_parameters: Sequence[Mapping[str, Any]], pcell_parameters: Sequence[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    """Compare each PCell parameter value with the CDF default of the same name, where one exists."""
    defaults = {str(item["name"]): item.get("default") for item in cdf_parameters}
    rows = []
    for item in pcell_parameters:
        name = str(item["name"])
        if name not in defaults:
            continue
        cdf_value, pcell_value = defaults[name], item.get("value")
        if item.get("type") == "boolean":
            # A CDF boolean default is t/nil; the PCell stores the strings TRUE/FALSE.
            equal = bool(cdf_value is True or _boolean(cdf_value)) == bool(_boolean(pcell_value))
        elif isinstance(cdf_value, (str, int, float)) and isinstance(pcell_value, (str, int, float)) \
                and not isinstance(cdf_value, bool) and not isinstance(pcell_value, bool):
            equal = same_value(str(cdf_value), str(pcell_value))
        else:
            equal = cdf_value == pcell_value
        rows.append({"name": name, "cdf_default": cdf_value, "pcell_value": pcell_value, "equal": equal})
    return rows


def evaluation_record(
    read: Mapping[str, Any],
    *,
    name: str,
    requested: Mapping[str, Any],
    cdf_parameters: Sequence[Mapping[str, Any]],
    marker_layer: str = DEFAULT_MARKER_LAYER,
) -> dict[str, Any]:
    """One evaluation of a device, in the published JSON form."""
    record: dict[str, Any] = {"name": name, "requested_parameters": dict(requested)}
    if read.get("read") != "ok":
        record.update({"status": "failed", "reason": read.get("read"), "messages": list(read.get("detail", []))})
        return record
    status = evaluation_status(read["shapes"], marker_layer=marker_layer)
    shapes = read["shapes"]
    record.update({
        "status": status["status"],
        "reason": status["reason"],
        "messages": status["messages"],
        "submaster_cell": read["submaster_cell"],
        "bbox": read["bbox"],
        "parameters": read["parameters"],
        "cdf_default_check": cdf_default_check(cdf_parameters, read["parameters"]),
        "terminals": read["terminals"],
        "lpps": [[layer, purpose] for layer, purpose in sorted({(s["layer"], s["purpose"]) for s in shapes})],
        "shape_count": len(shapes),
        "max_depth": max((int(s["depth"]) for s in shapes), default=0),
        "layers": group_shapes(shapes),
    })
    return record


# ---------------------------------------------------------------- live reads


def _execute(client: Any, skill: str, operation: str, timeout: int) -> str:
    result = client.execute_skill(skill, timeout=timeout)
    if getattr(result, "errors", None):
        raise RuntimeError(f"{operation} SKILL error: {result.errors}")
    return str(getattr(result, "output", "") or "")


def read_preflight(client: Any, *, pdk_library: str, scratch_library: str, scratch_cell: str) -> dict[str, Any]:
    skill = preflight_skill(pdk_library=pdk_library, scratch_library=scratch_library, scratch_cell=scratch_cell)
    return parse_preflight(_execute(client, skill, "layout preflight", 60))


def require_preflight(facts: Mapping[str, Any], *, expected_technology: str) -> None:
    """Stop before placing anything when an identity or scratch precondition is not met."""
    if facts["pdk_library"] != "ok":
        raise RuntimeError("PDK library is not visible in the verified CIW")
    if facts["scratch_library"] != "ok":
        raise RuntimeError("scratch library is not visible in the verified CIW")
    if facts["scratch_technology"] != expected_technology:
        raise RuntimeError(
            f"scratch library technology is {facts['scratch_technology']!r}, expected {expected_technology!r}"
        )
    if facts["scratch_cell_on_disk"] != "absent":
        raise RuntimeError("scratch cell name exists in the scratch library; choose an unused name")
    if facts["scratch_cellview_open"] not in {"closed", "s"}:
        raise RuntimeError("a non-scratch cellview with the scratch cell name is open")


def read_cdf_parameters(client: Any, library: str, cell: str) -> dict[str, Any]:
    return parse_cdf_parameters(_execute(client, cdf_parameters_skill(library, cell), f"CDF read {cell}", 30))


def read_device_layout(
    client: Any,
    *,
    pdk_library: str,
    cell: str,
    scratch_library: str,
    scratch_cell: str,
    parameters: str = "nil",
    timeout: int = 120,
) -> dict[str, Any]:
    skill = device_layout_skill(
        pdk_library=pdk_library,
        cell=cell,
        scratch_library=scratch_library,
        scratch_cell=scratch_cell,
        parameters=parameters,
    )
    return parse_device_layout(_execute(client, skill, f"layout read {cell}", timeout))


def capture_device(
    client: Any,
    *,
    pdk_library: str,
    cell: str,
    scratch_library: str,
    scratch_cell: str,
    parameter_sets: Sequence[Mapping[str, Any]] = (),
    marker_layer: str = DEFAULT_MARKER_LAYER,
) -> dict[str, Any]:
    """CDF parameters plus the PCell-default evaluation and each explicit parameter set of one device.

    Each entry of ``parameter_sets`` is ``{"name": str, "values": {param: value}}``;
    parameter types come from the PCell-default evaluation of the same device.
    """
    cdf = read_cdf_parameters(client, pdk_library, cell)
    common = {"pdk_library": pdk_library, "cell": cell, "scratch_library": scratch_library, "scratch_cell": scratch_cell}
    default = evaluation_record(
        read_device_layout(client, **common),
        name="pcell_default",
        requested={},
        cdf_parameters=cdf["parameters"],
        marker_layer=marker_layer,
    )
    evaluations = [default]
    types = {item["name"]: item["type"] for item in default.get("parameters", [])}
    for parameter_set in parameter_sets:
        name, values = str(parameter_set["name"]), dict(parameter_set["values"])
        try:
            parameters = parameter_list_skill(values, types)
        except ValueError as error:
            evaluations.append({"name": name, "requested_parameters": values, "status": "failed",
                                "reason": "invalid_parameters", "messages": [str(error)]})
            continue
        evaluations.append(evaluation_record(
            read_device_layout(client, **common, parameters=parameters),
            name=name,
            requested=values,
            cdf_parameters=cdf["parameters"],
            marker_layer=marker_layer,
        ))
    return {
        "source": {"library": pdk_library, "cell": cell, "view": LAYOUT_VIEW},
        "status": default["status"],
        "cdf": cdf,
        "evaluations": evaluations,
    }
