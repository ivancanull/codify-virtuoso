"""Run one explicitly named saved Maestro setup and bind its exact history."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Mapping

from .maestro_readback import assert_setup_matches_readback, read_saved_maestro_setup


COMPLETED_STATUSES = {"completed", "done", "passed", "success"}


def _require_result(result: Any, context: str) -> str:
    errors = getattr(result, "errors", None)
    if errors:
        raise RuntimeError("{}: {}".format(context, errors))
    return str(getattr(result, "output", "") or "").strip()


def _escape_skill(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _quoted_strings(raw: str) -> list[str]:
    """Decode Maestro's ordinary quoted-name lists without guessing GUI state."""
    return re.findall(r'"((?:\\.|[^"\\])*)"', raw)


def _session_title(client: Any, session: str) -> str:
    raw = _require_result(
        client.execute_skill(
            'let((found) found=nil foreach(w hiGetWindowList() '
            'when(car(errset(axlGetWindowSession(w) nil)) == "{}" '
            'found=hiGetWindowName(w))) found)'.format(_escape_skill(session)),
            timeout=30,
        ),
        "GUI window lookup for session {}".format(session),
    )
    return raw.strip().strip('"') if raw != "nil" else ""


def _resolve_gui_session(client: Any, library: str, cell: str, view: str = "maestro") -> tuple[str, bool]:
    """Use the single explicit target GUI session, or open it only when none exist."""
    raw_sessions = _require_result(client.execute_skill("maeGetSessions()", timeout=30), "maeGetSessions")
    sessions = _quoted_strings(raw_sessions)
    if not sessions:
        return client.maestro.open_gui_session(library, cell, timeout=120, view=view), True
    if len(sessions) != 1:
        raise RuntimeError("refusing to disrupt {} existing Maestro sessions".format(len(sessions)))
    session = sessions[0]
    title = _session_title(client, session)
    if not title:
        raise RuntimeError("existing Maestro session {} is background-only; close it before GUI execution".format(session))
    # Whole tokens: "maestro" must not match a "maestro_alt" window.
    tokens = title.replace("*", " ").split()
    if not (library in tokens and cell in tokens and view in tokens):
        raise RuntimeError("existing Maestro session does not match {}/{}/{}: {}".format(library, cell, view, title))
    if title.rstrip().endswith("*"):
        raise RuntimeError("refusing to run unsaved Maestro GUI setup: {}".format(title))
    return session, False


def read_saved_setup(client: Any, session: str) -> dict[str, Any]:
    """Read tests, analyses, outputs, variables, and corners from saved Maestro state."""
    raw_tests = _require_result(
        client.execute_skill('maeGetSetup(?session "{}")'.format(_escape_skill(session)), timeout=30),
        "maeGetSetup",
    )
    tests = _quoted_strings(raw_tests)
    if not tests:
        raise RuntimeError("saved Maestro setup contains no tests")
    test_records: dict[str, dict[str, Any]] = {}
    for test in tests:
        escaped = _escape_skill(test)
        enabled = _require_result(
            client.execute_skill('maeGetEnabledAnalysis("{}" ?session "{}")'.format(escaped, _escape_skill(session)), timeout=30),
            "maeGetEnabledAnalysis({})".format(test),
        )
        analyses = _quoted_strings(enabled)
        if not analyses:
            raise RuntimeError("Maestro test {!r} has no enabled analyses".format(test))
        analysis_details = {
            analysis: _require_result(
                client.execute_skill(
                    'maeGetAnalysis("{}" "{}" ?session "{}")'.format(escaped, _escape_skill(analysis), _escape_skill(session)),
                    timeout=30,
                ),
                "maeGetAnalysis({},{})".format(test, analysis),
            )
            for analysis in analyses
        }
        test_records[test] = {
            "enabled_analyses": analyses,
            "analysis_details": analysis_details,
            "outputs": _require_result(
                client.execute_skill('maeGetTestOutputs("{}" ?session "{}")'.format(escaped, _escape_skill(session)), timeout=30),
                "maeGetTestOutputs({})".format(test),
            ),
        }
    return {
        "tests": tests,
        "test_records": test_records,
        "variables": _require_result(client.execute_skill("asiGetDesignVarList(asiGetCurrentSession())", timeout=30), "asiGetDesignVarList"),
        "corners": _require_result(client.execute_skill('maeGetSetup(?session "{}" ?typeName "corners")'.format(_escape_skill(session)), timeout=30), "maeGetSetup(corners)"),
    }


def read_history_results(client: Any, session: str, history: str) -> dict[str, Any]:
    """Bind result tests and raw result directory to the history just returned by Maestro."""
    escaped_session, escaped_history = _escape_skill(session), _escape_skill(history)
    _require_result(
        client.execute_skill('maeOpenResults(?session "{}" ?history "{}")'.format(escaped_session, escaped_history), timeout=30),
        "maeOpenResults({})".format(history),
    )
    results_dir = _require_result(client.execute_skill("asiGetResultsDir(asiGetCurrentSession())", timeout=30), "asiGetResultsDir").strip('"')
    if not results_dir or "/{}/".format(history) not in results_dir:
        raise RuntimeError("result directory does not bind returned history {}: {}".format(history, results_dir))
    raw_tests = _require_result(client.execute_skill("maeGetResultTests()", timeout=30), "maeGetResultTests")
    tests = _quoted_strings(raw_tests)
    if not tests:
        raise RuntimeError("history {} has no result tests".format(history))
    return {
        "history": history,
        "results_dir": results_dir,
        "tests": {
            test: _require_result(
                client.execute_skill('maeGetResultOutputs(?testName "{}")'.format(_escape_skill(test)), timeout=30),
                "maeGetResultOutputs({})".format(test),
            )
            for test in tests
        },
    }


def _history_root(results_dir: str, history: str) -> Path:
    result_path = Path(results_dir)
    try:
        history_index = result_path.parts.index(history)
    except ValueError as error:
        raise RuntimeError("result path does not contain history {}: {}".format(history, results_dir)) from error
    return Path(*result_path.parts[: history_index + 1])


def read_history_point_statuses(results_dir: str, history: str) -> dict[str, dict[str, dict[str, Any]]]:
    """Each point's per-test Spectre status: <history>/<point>/<test>/psf/logStatus (or <history>/psf/<test>/psf).

    A history has one point per corner (and per corner temperature); a Nominal-only setup has point 1.
    """
    history_root = _history_root(results_dir, history)
    points: dict[str, dict[str, dict[str, Any]]] = {}
    for log_status in sorted(history_root.rglob("logStatus")):
        relative = log_status.relative_to(history_root).parts
        if len(relative) != 4 or not (relative[0].isdigit() or relative[0] == "psf"):
            continue
        # <history>/psf/<test>/psf is the single-point layout: it is point 1.
        point, test_name = ("1" if relative[0] == "psf" else relative[0]), relative[1]
        if relative[0] == "psf" and test_name in points.get(point, {}):
            continue
        lines = log_status.read_text(encoding="utf-8", errors="replace").splitlines()
        failed = [line for line in lines if line.rstrip().endswith("\tFAIL")]
        passed = [line for line in lines if line.rstrip().endswith("\tPASS")]
        points.setdefault(point, {})[test_name] = {
            "log_status": str(log_status),
            "status": "failed" if failed else "passed" if passed else "unknown",
            "failure_lines": failed,
        }
    # A point whose simulation never started (for example a netlist or model error) writes no logStatus:
    # it must still be reported, as missing, not silently dropped.
    for point_dir in (p for p in history_root.iterdir() if p.is_dir() and p.name.isdigit()):
        for test_dir in (t for t in point_dir.iterdir() if t.is_dir()):
            points.setdefault(point_dir.name, {}).setdefault(
                test_dir.name, {"log_status": None, "status": "missing", "failure_lines": []})
    if not points:
        raise RuntimeError("history {} contains no test logStatus files".format(history))
    return dict(sorted(points.items(), key=lambda item: int(item[0])))


def read_history_test_statuses(results_dir: str, history: str) -> dict[str, dict[str, Any]]:
    """Per-test status of a single-point history (a multi-point one needs read_history_point_statuses)."""
    points = read_history_point_statuses(results_dir, history)
    if len(points) != 1:
        raise RuntimeError("history {} has {} points; read them per point".format(history, len(points)))
    return next(iter(points.values()))


_SECTION = re.compile(r'^include\s+"([^"]+)"\s+section=(\S+)', re.M)
_TEMP = re.compile(r"\btemp=(\S+)")


def read_point_conditions(results_dir: str, history: str, point: str, test: str) -> dict[str, Any]:
    """The model sections and temperature one point actually ran with, read from its own netlist."""
    deck = _history_root(results_dir, history) / point / test / "netlist" / "input.scs"
    text = deck.read_text(encoding="utf-8", errors="replace")
    temperatures = _TEMP.findall(text)
    if len(set(temperatures)) != 1:
        raise RuntimeError("point {} netlist does not state one temperature: {}".format(point, temperatures))
    return {"netlist": str(deck), "temperature": temperatures[0],
            "model_sections": [{"file": file, "section": section} for file, section in _SECTION.findall(text)]}


def _require_exact_test_history(
    *,
    history: str,
    expected_tests: list[str],
    results: Mapping[str, Any],
    test_statuses: Mapping[str, Any],
) -> None:
    result_tests = sorted(str(test) for test in results["tests"])
    status_tests = sorted(str(test) for test in test_statuses)
    expected = sorted(expected_tests)
    if result_tests != expected or status_tests != expected:
        raise RuntimeError(
            "history {} does not contain exactly the saved enabled tests {}: "
            "result_tests={}, status_tests={}".format(
                history, expected, result_tests, status_tests
            )
        )


def run_saved_maestro(
    client: Any,
    library: str,
    cell: str,
    *,
    timeout: int,
    expected_readback: Mapping[str, Any] | None = None,
    view: str = "maestro",
    close_opened_session: bool = False,
) -> dict[str, Any]:
    """Run every declared saved test into an explicit, test-bound history.

    With close_opened_session, a GUI session this call opened is closed (without saving) after
    the run, so no session is left holding the view; a session that already existed is kept.
    """
    session, opened_here = _resolve_gui_session(client, library, cell, view)
    try:
        setup_before = read_saved_setup(client, session)
        readback_verification: dict[str, str] | None = None
        if expected_readback is not None:
            current_setup = read_saved_maestro_setup(client, library, cell, session=session, view=view)
            assert_setup_matches_readback(expected_readback, current_setup)
            readback_verification = {
                "status": "matched",
                "setup_sha256": str(expected_readback["setup_sha256"]),
            }
        client.maestro.save_setup(library, cell, session=session, view=view)
        history, completion = client.maestro.run_and_wait(session=session, timeout=timeout)
        history_name = str(history).strip().strip('"')
        status = str(completion).strip().lower()
        if not history_name or status not in COMPLETED_STATUSES:
            raise RuntimeError("Maestro execution did not complete: {} {}".format(history, completion))
        results = read_history_results(client, session, history_name)
        point_statuses = read_history_point_statuses(results["results_dir"], history_name)
        for point, test_statuses in point_statuses.items():
            _require_exact_test_history(
                history="{} point {}".format(history_name, point),
                expected_tests=list(setup_before["tests"]),
                results=results,
                test_statuses=test_statuses,
            )
        first_test = setup_before["tests"][0]
        points = {
            point: {"tests": test_statuses,
                    "conditions": read_point_conditions(results["results_dir"], history_name, point, first_test)}
            for point, test_statuses in point_statuses.items()
        }
        executions = {
            test: {
                "history": history_name,
                "completion": str(completion),
                "results": {"history": history_name, "results_dir": results["results_dir"], "outputs": results["tests"][test]},
                # Single-point histories keep the earlier record shape; every point is under "points".
                "test_status": point_statuses[next(iter(point_statuses))][test] if len(point_statuses) == 1 else None,
                "status": "completed" if all(statuses[test]["status"] == "passed" for statuses in point_statuses.values())
                else "partial_failure",
            }
            for test in setup_before["tests"]
        }
        return {
            "session": session,
            "opened_gui_session": opened_here,
            "setup_before": setup_before,
            "readback_verification": readback_verification,
            "executions": executions,
            "points": points,
            "status": "partial_failure"
            if any(execution["status"] != "completed" for execution in executions.values())
            else "completed",
        }
    finally:
        try:
            client.execute_skill("maeCloseResults()", timeout=30)
        except Exception:
            pass
        # By default leave the explicit Maestro window open for post-run inspection;
        # the caller owns its lifecycle and can close it after reviewing results.
        if close_opened_session and opened_here:
            client.maestro.close_gui_session(session, save=False)
