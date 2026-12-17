"""The dialog check names a blocking window after a stalled request and does nothing else."""

from types import SimpleNamespace

from codify_virtuoso import dialogs


class Report(dict):
    def model_dump(self):
        return dict(self)


BLOCKED = Report(status="blocked", target={"pid": 7}, diagnostics=[],
                 dialogs=[{"title": "Save Changes", "window_id": "0x20"}])


class FakeDialogs:
    def __init__(self, report):
        self.report, self.probes, self.remembered = report, 0, 0

    def probe(self, timeout):
        self.probes += 1
        return self.report

    def remember_pid(self, timeout):
        self.remembered += 1
        return True


def client(result, report=BLOCKED):
    fake = SimpleNamespace(dialogs=FakeDialogs(report))
    fake.execute_skill = lambda code, *a, **k: result
    return fake


def result(ok, errors=()):
    return SimpleNamespace(ok=ok, errors=list(errors), metadata={}, output="")


def test_success_is_not_inspected():
    c = dialogs.watch(client(result(True)))
    c.execute_skill("1+2")
    assert c.dialogs.probes == 0


def test_skill_error_is_not_inspected():
    c = dialogs.watch(client(result(False, ["geGetEditCellView: argument #1 should be a window"])))
    c.execute_skill("x")
    assert c.dialogs.probes == 0


def test_timeout_names_the_dialog_and_presses_nothing():
    c = dialogs.watch(client(result(False, ["Socket timeout after 5s"])))
    r = c.execute_skill("x")
    assert c.dialogs.probes == 1
    assert "'Save Changes' (window 0x20)" in r.errors[0] and "pressed nothing" in r.errors[0]
    assert r.errors[1] == "Socket timeout after 5s"
    assert r.metadata["codify_dialog_check"]["status"] == "blocked"


def test_unknown_is_never_reported_clear():
    c = dialogs.watch(client(result(False, ["IPC lane is busy"]), report=None))
    r = c.execute_skill("x")
    assert r.errors[0].startswith("Could not tell whether a dialog blocks Virtuoso")


def test_watch_once_and_remember_in_memory():
    c = dialogs.watch(dialogs.watch(client(result(False, ["timed out"]))))
    c.execute_skill("x")
    assert c.dialogs.probes == 1
    assert dialogs.remember(c) and c.dialogs.remembered == 1


def test_client_without_dialogs_is_left_alone():
    plain = SimpleNamespace(execute_skill=lambda *a, **k: result(False, ["timeout"]))
    assert dialogs.watch(plain) is plain and dialogs.remember(plain) is False
