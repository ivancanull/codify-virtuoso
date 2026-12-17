from __future__ import annotations

from pathlib import Path

from codify_virtuoso.cadence.ocean_runner import run_ocean_script


class _Result:
    errors = []
    output = "t"


class _Client:
    def __init__(self) -> None:
        self.commands: list[str] = []

    def execute_skill(self, command: str, timeout: int) -> _Result:
        self.commands.append(command)
        return _Result()


def test_runs_only_the_explicit_ocean_script(tmp_path: Path) -> None:
    client = _Client()
    source = tmp_path / "ac.ocn"
    staged = tmp_path / "ciw-ac.ocn"
    source.write_text("run()\nexit()\n", encoding="utf-8")
    assert run_ocean_script(client, source, staged) == "t"
    assert staged.read_text(encoding="utf-8") == "run()\n"
    assert client.commands == ['load("{}")'.format(staged)]
