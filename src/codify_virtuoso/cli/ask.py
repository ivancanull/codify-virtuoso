"""codify ask: the Virtuoso "Ask Claude" button (F9) and its link to a running Claude Code session."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from ..cadence import ask, ask_layout as al
from ..workspace.project import Workspace


NO_SESSION_EXIT = 3


def register(groups, common: argparse.ArgumentParser) -> None:
    group = groups.add_parser("ask", help="Ask Claude: layout-window button -> running Claude Code session",
                              parents=[common])
    verbs = group.add_subparsers(dest="verb", required=True, metavar="VERB")

    load = verbs.add_parser("load", parents=[common],
                            help="install the Claude menu and key in the live session ([ask] in project.toml)")
    load.set_defaults(handler=_load, needs_workspace=True)

    attach = verbs.add_parser("attach", parents=[common],
                              help="make the Claude Code session running this command the F9 target; "
                                   "lists requests already waiting")
    attach.add_argument("--cells", nargs="+", metavar="PATTERN",
                        help="only take requests from these CELL or CELL/VIEW patterns (fnmatch, e.g. "
                             "'BIAS_CELL' or 'TOP_CELL/layout_v2*'); the default session "
                             "keeps the rest")
    attach.set_defaults(handler=_attach, needs_workspace=True)

    send = verbs.add_parser("send", parents=[common],
                            help=f"deliver one request JSON to the attached session (Virtuoso runs this; "
                                 f"exit {NO_SESSION_EXIT} = no attached session, the request stays)")
    send.add_argument("request", type=Path)
    send.set_defaults(handler=_send, needs_workspace=True)

    pending = verbs.add_parser("pending", parents=[common], help="requests waiting in the inbox")
    pending.set_defaults(handler=_pending, needs_workspace=True)

    highlight = verbs.add_parser("highlight", parents=[common],
                                 help="replace a window's Claude highlights from a JSON spec "
                                      "{window, items:[{severity, kind, coords, label}], label_height}")
    highlight.add_argument("spec", type=Path)
    highlight.add_argument("--png", type=Path, help="also export the window view to this PNG")
    highlight.set_defaults(handler=_highlight, needs_workspace=True)

    clear = verbs.add_parser("clear", parents=[common], help="remove a window's Claude highlights")
    clear.add_argument("window", type=int)
    clear.set_defaults(handler=_clear, needs_workspace=True)

    _register_layout(verbs, common)


# ---- layout tools: look at an area, then edit it in one call -----------------------------------------

TARGET_HELP = "a window number (its edit cellview) or LIB/CELL/VIEW"


def _layout_parser(verbs, common, name: str, help_text: str, *, edit: bool = True):
    parser = verbs.add_parser(name, parents=[common], help=help_text)
    parser.add_argument("target", help=TARGET_HELP)
    parser.add_argument("--profile", help="Bridge profile (default: the library's profile in project.toml)")
    if edit:
        parser.add_argument("--preview", action="store_true",
                            help="show the planned shapes as highlights in the window and change nothing")
        parser.add_argument("--json", action="store_true", help="print the plan / readback as JSON")
    return parser


def _box_arg(parser, required=True, help_text="the area: X1 Y1 X2 Y2 (um, edit-cell coordinates)"):
    parser.add_argument("--box", nargs=4, type=float, metavar=("X1", "Y1", "X2", "Y2"), required=required,
                        help=help_text)


def _register_layout(verbs, common) -> None:
    look = _layout_parser(verbs, common, "look", "exact geometry report of an area: arrays and their grids, "
                          "instances, and per metal layer the metal, free strips, enclosed gaps, slivers, jogs",
                          edit=False)
    look.add_argument("--at", nargs=2, type=float, metavar=("X", "Y"), help="the point of interest (cursor)")
    look.add_argument("--radius", type=float, default=15.0, help="half size of the area around --at (um)")
    _box_arg(look, required=False, help_text="the area instead of --at/--radius")
    look.add_argument("--layers", nargs="+", help="metal layers to report (default: every metal layer with shapes)")
    look.add_argument("--sliver", type=float, help="report free strips narrower than this (default: smallest pitch)")
    look.add_argument("--jog", type=float, default=0.5, help="report outline steps shorter than this (um)")
    look.add_argument("--hole-max", type=float, help="ignore enclosed free spots up to this size (default 1 um)")
    look.add_argument("--json", action="store_true", help="print the raw region JSON")
    look.set_defaults(handler=_look, needs_workspace=True)

    fill = _layout_parser(verbs, common, "fill", "fill the free part of an area: tile arrays on the grid of an "
                          "existing array (--like), or plain rectangles on one layer (--layer)")
    _box_arg(fill)
    which = fill.add_mutually_exclusive_group(required=True)
    which.add_argument("--like", metavar="ARRAY", help="copy this array's tile, pitch and grid phase")
    which.add_argument("--layer", help="fill with rectangles on this layer")
    fill.add_argument("--clearance", type=float, default=0.0, help="keep this far from existing metal (um)")
    fill.add_argument("--avoid", nargs="+", default=[], metavar="LAYER",
                      help="also keep tiles off metal on these layers")
    fill.add_argument("--remainder", action="store_true",
                      help="with --like: fill what is left, narrower than a tile, with rectangles")
    fill.add_argument("--name", help="with --like: name of the first new array")
    fill.set_defaults(handler=_fill, needs_workspace=True)

    extend = _layout_parser(verbs, common, "extend", "grow an array row by row (or column by column) on one side "
                            "while the new tiles are free")
    extend.add_argument("array")
    extend.add_argument("--side", choices=al.SIDES, required=True)
    extend.add_argument("--until", type=float, help="do not go past this x (left/right) or y (bottom/top)")
    extend.add_argument("--clearance", type=float, default=0.0)
    extend.add_argument("--avoid", nargs="+", default=[], metavar="LAYER")
    extend.set_defaults(handler=_extend, needs_workspace=True)

    chop = _layout_parser(verbs, common, "chop", "cut an area out of an array (it splits into rectangular "
                          "arrays) or out of every top-level shape on a layer")
    _box_arg(chop)
    what = chop.add_mutually_exclusive_group(required=True)
    what.add_argument("--array")
    what.add_argument("--layer")
    chop.add_argument("--purpose", default="drawing")
    chop.set_defaults(handler=_chop, needs_workspace=True)

    vias = _layout_parser(verbs, common, "vias", "Virtuoso's via engine: rule-correct via arrays (a whole stack "
                          "when the layers are apart) where metals overlap in the area")
    _box_arg(vias)
    vias.add_argument("--from", dest="bottom", required=True, metavar="LAYER", help="bottom metal")
    vias.add_argument("--to", dest="top", required=True, metavar="LAYER", help="top metal")
    vias.set_defaults(handler=_vias, needs_workspace=True)

    stretch = _layout_parser(verbs, common, "stretch", "move one edge of a top-level rectangle to a coordinate "
                             "(make it flush with another edge)")
    stretch.add_argument("--layer", required=True)
    stretch.add_argument("--purpose", default="drawing")
    stretch.add_argument("--rect", nargs=4, type=float, metavar=("X1", "Y1", "X2", "Y2"), required=True,
                         help="the rectangle as it is now")
    stretch.add_argument("--side", choices=al.SIDES, required=True)
    stretch.add_argument("--to", type=float, required=True)
    stretch.set_defaults(handler=_stretch, needs_workspace=True)


def config_of(ws: Workspace):
    if ws.config.ask is None:
        raise ValueError(f"project config has no [ask] section: {ws.config_path}")
    return ws.config.ask


def _client(ws: Workspace, profile: str | None = None):
    from dataclasses import replace
    from ..session import connect_verified
    config = ws.config
    if profile:
        import os
        os.environ["VB_PROFILE"] = profile   # the env file's own VB_PROFILE must not win
        config = replace(config, library=replace(config.library, profile=profile))
    return connect_verified(config).client


def _load(args: argparse.Namespace, ws: Workspace):
    return ask.install(_client(ws), config_of(ws), ask.send_command(ws.root)), 0


def _attach(args: argparse.Namespace, ws: Workspace):
    return ask.attach(config_of(ws), cells=args.cells), 0


def _send(args: argparse.Namespace, ws: Workspace):
    try:
        return ask.send(config_of(ws), args.request.resolve()), 0
    except ask.NoSession as error:
        return {"status": "no_session", "error": str(error), "request": str(args.request)}, NO_SESSION_EXIT


def _pending(args: argparse.Namespace, ws: Workspace):
    return {"status": "ok", "pending": ask.pending(config_of(ws))}, 0


def _highlight(args: argparse.Namespace, ws: Workspace):
    spec = json.loads(args.spec.read_text())
    skill = ask.highlight_skill(spec["window"], spec["items"], spec.get("label_height", 1.0), args.png)
    result = _client(ws).execute_skill(skill, timeout=60)
    if getattr(result, "errors", None):
        return {"status": "failed", "error": result.errors}, 1
    return {"status": "shown", "items": len(spec["items"]), "png": str(args.png) if args.png else None}, 0


def _clear(args: argparse.Namespace, ws: Workspace):
    result = _client(ws).execute_skill(ask.clear_skill(args.window), timeout=30)
    return {"status": "failed" if getattr(result, "errors", None) else "cleared", "window": args.window}, 0


def _target(text: str) -> int | str:
    return int(text) if text.isdigit() else text


def _run(client, skill: str, timeout: int = 120) -> dict:
    result = client.execute_skill(skill, timeout=timeout)
    if getattr(result, "errors", None):
        raise RuntimeError(f"SKILL failed: {result.errors}")
    out = str(getattr(result, "output", "")).strip()
    if out.startswith('"'):
        out = json.loads(out)
    return json.loads(out)


def _region(client, target, area, layers=None, hole_max=None) -> "al.Region":
    return al.Region.from_json(_run(client, al.region_skill(target, area, layers, hole_max)))


def _margin_box(area, margin):
    return (area[0] - margin, area[1] - margin, area[2] + margin, area[3] + margin)


def _look(args: argparse.Namespace, ws: Workspace):
    if args.box:
        area = tuple(args.box)
    elif args.at:
        x, y = args.at
        area = (x - args.radius, y - args.radius, x + args.radius, y + args.radius)
    else:
        raise ValueError("give --at X Y or --box X1 Y1 X2 Y2")
    client = _client(ws, args.profile)
    raw = _run(client, al.region_skill(_target(args.target), area, args.layers, args.hole_max))
    if args.json:
        return raw, 0
    text = al.look_text(al.Region.from_json(raw), tuple(args.at) if args.at else None,
                        sliver=args.sliver, jog=args.jog)
    return text, 0


def _finish(args, client, ops, region=None):
    """Preview (highlights only) or apply the planned operations; a short readback."""
    target = _target(args.target)
    if not ops:
        return "nothing to do: no free place for it", 0
    if args.preview:
        shown = ""
        if isinstance(target, int):
            client.execute_skill(ask.highlight_skill(target, al.preview_items(ops, region)), timeout=60)
            shown = f", shown in window {target}"
        if args.json:
            return {"status": "preview", "ops": ops}, 0
        return f"preview: {len(ops)} operation(s){shown}; nothing changed\n" + "\n".join(map(json.dumps, ops)), 0
    result = _run(client, al.apply_skill(target, ops))
    code = 0 if result["status"] == "ok" else 1
    return (result if args.json else al.apply_text(result)), code


def _fill(args: argparse.Namespace, ws: Workspace):
    client = _client(ws, args.profile)
    area = tuple(args.box)
    region = _region(client, _target(args.target), _margin_box(area, 5.0 + args.clearance))
    if args.like:
        ops = al.plan_fill_array(region, args.like, area, clearance=args.clearance, avoid=args.avoid,
                                 name=args.name, remainder=args.remainder)
    else:
        ops = al.plan_fill_rect(region, args.layer, area, clearance=args.clearance)
    return _finish(args, client, ops, region)


def _extend(args: argparse.Namespace, ws: Workspace):
    client = _client(ws, args.profile)
    target = _target(args.target)
    probe = _run(client, al.region_skill(target, (-1e6, -1e6, 1e6, 1e6), ["__none__"]))
    match = [a for a in probe["arrays"] if a["name"] == args.array]
    if not match:
        raise ValueError(f"no array {args.array!r} in {probe['cellview']}")
    bbox = al.box(match[0]["bbox"])
    reach = args.until if args.until is not None else None
    far = 200.0
    x1, y1, x2, y2 = bbox
    area = {"right": (x1, y1, reach if reach is not None else x2 + far, y2),
            "left": (reach if reach is not None else x1 - far, y1, x2, y2),
            "top": (x1, y1, x2, reach if reach is not None else y2 + far),
            "bottom": (x1, reach if reach is not None else y1 - far, x2, y2)}[args.side]
    region = _region(client, target, _margin_box(area, 1.0 + args.clearance))
    ops = al.plan_extend_array(region, args.array, args.side, until=args.until, clearance=args.clearance,
                               avoid=args.avoid)
    return _finish(args, client, ops, region)


def _chop(args: argparse.Namespace, ws: Workspace):
    client = _client(ws, args.profile)
    area = tuple(args.box)
    if args.array:
        probe = _run(client, al.region_skill(_target(args.target), (-1e6, -1e6, 1e6, 1e6), ["__none__"]))
        region = al.Region.from_json(probe)
        ops = al.plan_chop_array(region, args.array, area)
    else:
        region = None
        ops = [["chop", args.layer, args.purpose, [[area[0], area[1]], [area[2], area[3]]]]]
    return _finish(args, client, ops, region)


def _vias(args: argparse.Namespace, ws: Workspace):
    client = _client(ws, args.profile)
    b = args.box
    return _finish(args, client, [["vias", [[b[0], b[1]], [b[2], b[3]]], args.bottom, args.top]])


def _stretch(args: argparse.Namespace, ws: Workspace):
    client = _client(ws, args.profile)
    ops = al.plan_stretch_rect(args.layer, args.purpose, tuple(args.rect), args.side, args.to, 0.0)
    return _finish(args, client, ops)
