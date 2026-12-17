"""Shared low-level helpers for manifest-owned Maestro operations."""

from __future__ import annotations

import re
from typing import Any


def skill_atom(value: object) -> str:
    """Encode a scalar/list value for an explicit SKILL argument."""
    if value is True:
        return "t"
    if value is False or value is None:
        return "nil"
    if isinstance(value, list):
        if not all(isinstance(item, str) or item is None for item in value):
            raise ValueError("Maestro list-valued options require strings or nil values")
        return "(" + " ".join(skill_atom(item) for item in value) + ")"
    return '"{}"'.format(str(value).replace('"', '\\"'))


def maestro_view_exists(client: Any, library: str, cell: str, *, view: str = "maestro") -> bool:
    """Check an explicit Maestro view without relying on GUI focus."""
    if not view:
        raise ValueError("Maestro view must be nonempty")
    result = client.execute_skill(
        'if(ddGetObj("{}" "{}" "{}") "t" "nil")'.format(library, cell, view),
        timeout=30,
    )
    if getattr(result, "errors", None):
        raise RuntimeError("Maestro target lookup failed: {}".format(result.errors))
    return str(getattr(result, "output", "")).strip().strip('"') == "t"


def switch_view_list_set_skill(test: str, views: list[str], *, session: str) -> str:
    """Build the switch-view-list write for one saved test's ADE session.

    It goes through asiSetEnvOptionVal on the test session: maeSetEnvOption
    reports success for 'switchViewList without setting it.
    """
    if not views or not all(isinstance(view, str) and view for view in views):
        raise ValueError("switch view list requires nonempty view names")
    return (
        "let((ts) ts = maeGetTestSession({} ?session {}) "
        'unless(ts error("no ADE test session")) '
        "asiSetEnvOptionVal(ts 'switchViewList list({})))".format(
            skill_atom(test), skill_atom(session), " ".join(skill_atom(v) for v in views)
        )
    )


def switch_view_list_get_skill(test: str, *, session: str) -> str:
    return (
        "let((ts) ts = maeGetTestSession({} ?session {}) "
        'unless(ts error("no ADE test session")) '
        "asiGetEnvOptionVal(ts 'switchViewList))".format(skill_atom(test), skill_atom(session))
    )


def set_switch_view_list(client: Any, test: str, views: list[str], *, session: str) -> list[str]:
    """Set one test's switch view list and return what the session now holds.

    The write is read back and compared, because the setter's return value
    does not prove the option took.
    """
    from .maestro_readback import parse_skill_datum

    written = client.execute_skill(switch_view_list_set_skill(test, views, session=session), timeout=30)
    if getattr(written, "errors", None):
        raise RuntimeError("switchViewList write failed: {}".format(written.errors))
    read = client.execute_skill(switch_view_list_get_skill(test, session=session), timeout=30)
    if getattr(read, "errors", None):
        raise RuntimeError("switchViewList readback failed: {}".format(read.errors))
    stored = parse_skill_datum(str(getattr(read, "output", "") or ""), context="switchViewList")
    if stored != list(views):
        raise RuntimeError("switchViewList holds {!r}, not the requested {!r}".format(stored, views))
    return stored


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _output(result: Any, context: str) -> str:
    if getattr(result, "errors", None):
        raise RuntimeError("{} failed: {}".format(context, result.errors))
    return str(getattr(result, "output", "") or "").strip()


def maestro_sessions_on_view(client: Any, library: str, cell: str, *, view: str = "maestro") -> list[dict[str, object]]:
    """List the open Maestro sessions (GUI or background) that hold one explicit view.

    A held view cannot be safely replaced or deleted: deleting it under an open session leaves
    files the session still holds, and the result is an empty, unreadable view.
    """
    sessions = re.findall(r'"((?:\\.|[^"\\])*)"', _output(client.execute_skill("maeGetSessions()", timeout=30), "maeGetSessions"))
    held: list[dict[str, object]] = []
    for session in sessions:
        escaped = _escape(session)
        identity = _output(
            client.execute_skill(
                'list(axlGetSessionLibName("{0}") axlGetSessionCellName("{0}") axlGetSessionViewName("{0}"))'.format(escaped),
                timeout=30,
            ),
            "identity of Maestro session {}".format(session),
        )
        if re.findall(r'"((?:\\.|[^"\\])*)"', identity) != [library, cell, view]:
            continue
        title = _output(
            client.execute_skill(
                'let((found) found=nil foreach(w hiGetWindowList() '
                'when(car(errset(axlGetWindowSession(w) nil)) == "{}" '
                'found=hiGetWindowName(w))) found)'.format(escaped),
                timeout=30,
            ),
            "GUI window lookup for session {}".format(session),
        )
        title = "" if title == "nil" else title.strip('"')
        held.append({"session": session, "gui": bool(title), "title": title})
    return held


# A declared PVT corner: model sections that replace the test defaults, and a temperature list Maestro
# expands into one point per value. "Nominal" is Maestro's built-in corner (the tests' own models and
# temperature); it is never declared and has no setup-database object.
BUILTIN_CORNER = "Nominal"
CORNER_TEMPERATURE = "temperature"


def corner_setup_skill(corner: dict[str, Any], *, session: str) -> str:
    """One SKILL transaction (re)building a declared corner in an open session.

    A corner's model list replaces the tests' whole model list (it does not override one entry), so it
    must name every model file the tests include, in netlist order; an empty section means a file
    included without a section. An existing corner of the same name is deleted first, so the saved
    model list is exactly the declared one, in the declared order.
    """
    name, escaped_session = _escape(corner["name"]), _escape(session)
    models = "".join(
        'model = axlPutModel(corn "{}") axlSetModelFile(model "{}") {}'.format(
            _escape(model["file"].rsplit("/", 1)[-1]), _escape(model["file"]),
            'axlSetModelSection(model "{}") '.format(_escape(model["section"])) if model["section"] else "")
        for model in corner["models"]
    )
    return (
        'let((sdb corn model) sdb = axlGetMainSetupDB("{s}") '
        'when(axlGetCorner(sdb "{n}") maeDeleteCorner("{n}" ?session "{s}")) '
        'maeSetCorner("{n}" ?session "{s}") '
        'maeSetVar("{v}" "{t}" ?typeName "corner" ?typeValue list("{n}") ?session "{s}") '
        'corn = axlGetCorner(sdb "{n}") '
        'unless(corn error("corner {n} was not created")) {m}axlSetEnabled(corn t) t)'
    ).format(n=name, s=escaped_session, v=CORNER_TEMPERATURE, t=_escape(" ".join(corner["temperatures"])), m=models)


def read_saved_corners(client: Any, session: str) -> dict[str, dict[str, Any]]:
    """Every saved corner with its enabled flag, variables and model overrides (setup database)."""
    escaped_session = _escape(session)
    names = re.findall(r'"((?:\\.|[^"\\])*)"', _output(
        client.execute_skill('maeGetSetup(?session "{}" ?typeName "corners")'.format(escaped_session), timeout=30),
        "maeGetSetup(corners)"))
    corners: dict[str, dict[str, Any]] = {}
    for name in names:
        if name == BUILTIN_CORNER:
            corners[name] = {"builtin": True}
            continue
        prefix = 'let((corn) corn = axlGetCorner(axlGetMainSetupDB("{}") "{}") unless(corn error("no corner {}")) '.format(
            escaped_session, _escape(name), _escape(name))
        enabled = _output(client.execute_skill(prefix + 'if(axlGetEnabled(corn) "t" "nil"))', timeout=30), "corner {} enabled".format(name))
        variables = re.findall(r'"((?:\\.|[^"\\])*)"', _output(client.execute_skill(
            prefix + 'mapcar(lambda((v) list(v axlGetVarValue(axlGetVar(corn v)))) cadr(axlGetVars(corn))))', timeout=30),
            "corner {} variables".format(name)))
        models = re.findall(r'"((?:\\.|[^"\\])*)"', _output(client.execute_skill(
            prefix + 'mapcar(lambda((m) let((h) h = axlGetModel(corn m) list(axlGetModelFile(h) or(axlGetModelSection(h) "")))) '
            'cadr(axlGetModels(corn))))', timeout=30), "corner {} models".format(name)))
        if len(variables) % 2 or len(models) % 2:
            raise RuntimeError("corner {} readback is not name/value pairs".format(name))
        values = dict(zip(variables[::2], variables[1::2]))
        corners[name] = {
            "enabled": enabled.strip('"') == "t",
            "temperatures": values.pop(CORNER_TEMPERATURE, "").split(),
            "variables": values,
            "models": [{"file": file, "section": section} for file, section in zip(models[::2], models[1::2])],
        }
    return corners
