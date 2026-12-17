"""Run one temporary Maestro design-variable coordinate without saving the view."""

from __future__ import annotations

from typing import Any

from .maestro_runner import (
    COMPLETED_STATUSES,
    _escape_skill,
    _quoted_strings,
    _require_result,
    read_history_results,
    read_history_test_statuses,
    read_saved_setup,
)


def _get_sessions(client: Any) -> list[str]:
    raw = _require_result(client.execute_skill("maeGetSessions()", timeout=30), "maeGetSessions")
    return _quoted_strings(raw)


def _get_var(client: Any, session: str, name: str, test: str) -> str:
    raw = _require_result(
        client.execute_skill(
            'maeGetVar("{}" ?typeName "test" ?typeValue "{}" ?session "{}")'.format(
                _escape_skill(name), _escape_skill(test), _escape_skill(session)
            ),
            timeout=30,
        ),
        "maeGetVar({})".format(name),
    )
    return raw.strip('"')


def _set_var(client: Any, session: str, name: str, value: str, test: str) -> str:
    return _require_result(
        client.execute_skill(
            'maeSetVar("{}" "{}" ?typeName "test" ?typeValue \'("{}") ?session "{}")'.format(
                _escape_skill(name), _escape_skill(value), _escape_skill(test), _escape_skill(session)
            ),
            timeout=30,
        ),
        "maeSetVar({})".format(name),
    )


def validate_coordinate(variables: dict[str, str]) -> None:
    """Reject malformed input before opening a Maestro session."""
    if not variables:
        raise ValueError("a coordinate requires at least one variable")
    for name, value in variables.items():
        if not isinstance(name, str) or not name.strip():
            raise ValueError("coordinate variable names must be nonempty strings")
        if not isinstance(value, str) or not value.strip():
            raise ValueError("coordinate value for {} must be a nonempty string".format(name))


def run_maestro_coordinate(
    client: Any,
    library: str,
    cell: str,
    variables: dict[str, str],
    *,
    view: str = "maestro",
    timeout: int,
) -> dict[str, Any]:
    """Run all saved enabled tests at one temporary coordinate.

    The caller must supply a client with no active Maestro session.  This makes
    the runner the sole owner of the temporary in-memory edit and lets it close
    the GUI with ``save=False`` after restoring the original values.
    """
    validate_coordinate(variables)
    if not view:
        raise ValueError("Maestro view must be nonempty")
    existing = _get_sessions(client)
    if existing:
        raise RuntimeError("refusing coordinate run while Maestro sessions are already open: {}".format(existing))

    session = client.maestro.open_gui_session(library, cell, view=view, timeout=120)
    originals: dict[str, dict[str, str]] = {}
    applied: dict[str, dict[str, str]] = {}
    restoration: dict[str, dict[str, dict[str, str]]] = {}
    results_open = False
    outcome: dict[str, Any] | None = None
    try:
        setup_before = read_saved_setup(client, session)
        tests = list(setup_before["tests"])
        declared = set(_quoted_strings(str(setup_before["variables"])))
        # asiGetDesignVarList is an association list, so retain a conservative
        # substring fallback for Cadence releases that print it differently.
        for name in variables:
            if declared and name not in declared and '"{}"'.format(name) not in str(setup_before["variables"]):
                raise ValueError("coordinate variable is not declared by saved Maestro setup: {}".format(name))
            originals[name] = {test: _get_var(client, session, name, test) for test in tests}

        for name, value in variables.items():
            applied[name] = {}
            for test in tests:
                _set_var(client, session, name, value, test)
                applied[name][test] = _get_var(client, session, name, test)

        history, completion = client.maestro.run_and_wait(session=session, timeout=timeout)
        history_name = str(history).strip().strip('"')
        completion_text = str(completion).strip()
        if not history_name or completion_text.lower() not in COMPLETED_STATUSES:
            raise RuntimeError("Maestro execution did not complete: {} {}".format(history, completion))
        result_record = read_history_results(client, session, history_name)
        results_open = True
        test_statuses = read_history_test_statuses(result_record["results_dir"], history_name)
        missing = sorted(set(result_record["tests"]) - set(test_statuses))
        if missing:
            raise RuntimeError("history {} lacks status for result tests {}".format(history_name, missing))
        outcome = {
            "maestro": {"library": library, "cell": cell, "view": view},
            "session": session,
            "opened_gui_session": True,
            "scope": "all_enabled_tests",
            "setup_before": setup_before,
            "coordinate_requested": variables,
            "coordinate_original": originals,
            "coordinate_readback": applied,
            "history": history_name,
            "completion": completion_text,
            "results": result_record,
            "test_statuses": test_statuses,
            "status": "partial_failure" if any(item["status"] != "passed" for item in test_statuses.values()) else "completed",
        }
    finally:
        for name in reversed(list(originals)):
            restoration[name] = {}
            for test in tests if 'tests' in locals() else []:
                try:
                    _set_var(client, session, name, originals[name][test], test)
                    restoration[name][test] = {
                        "requested": originals[name][test],
                        "readback": _get_var(client, session, name, test),
                    }
                except Exception as error:  # Preserve the primary simulation failure if present.
                    restoration[name][test] = {"requested": originals[name][test], "error": str(error)}
        try:
            if results_open:
                client.execute_skill("maeCloseResults()", timeout=30)
        finally:
            client.maestro.close_gui_session(session, save=False, view=view, timeout=120)
    if outcome is None:
        raise RuntimeError("coordinate run ended without a Maestro result")
    outcome["coordinate_restoration"] = restoration
    if any("error" in item for values in restoration.values() for item in values.values()):
        raise RuntimeError("failed to restore one or more temporary Maestro variables: {}".format(restoration))
    return outcome
