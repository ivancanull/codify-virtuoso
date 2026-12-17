from __future__ import annotations

from types import SimpleNamespace

import pytest

from codify_virtuoso.cadence.maestro_runner import (
    _quoted_strings,
    _require_exact_test_history,
    read_history_test_statuses,
    read_saved_setup,
)


def test_decodes_cadence_quoted_name_lists() -> None:
    assert _quoted_strings('(\"dc_op\" \"ac_small_signal\" \"hb_1tone\")') == ["dc_op", "ac_small_signal", "hb_1tone"]


class _Client:
    def execute_skill(self, skill: str, *, timeout: int) -> SimpleNamespace:
        if skill.startswith("maeGetSetup") and "typeName" not in skill:
            return SimpleNamespace(output='("dc" "ac")', errors=[])
        if skill.startswith("maeGetEnabledAnalysis"):
            return SimpleNamespace(output='("dc")' if '"dc"' in skill else '("ac")', errors=[])
        if skill.startswith("maeGetAnalysis"):
            return SimpleNamespace(output='(("anaName" "dc"))', errors=[])
        if skill.startswith("maeGetTestOutputs"):
            return SimpleNamespace(output='(("/OUT" net "/OUT"))', errors=[])
        if skill.startswith("asiGetDesignVarList"):
            return SimpleNamespace(output='(("VDD" "1"))', errors=[])
        if "typeName \"corners\"" in skill:
            return SimpleNamespace(output='("Nominal")', errors=[])
        raise AssertionError(skill)


def test_reads_all_saved_tests_without_hard_coding_analysis_names() -> None:
    setup = read_saved_setup(_Client(), "fnxSession7")
    assert setup["tests"] == ["dc", "ac"]
    assert setup["test_records"]["ac"]["enabled_analyses"] == ["ac"]


def test_rejects_test_with_no_enabled_analysis() -> None:
    class EmptyAnalysisClient(_Client):
        def execute_skill(self, skill: str, *, timeout: int) -> SimpleNamespace:
            if skill.startswith("maeGetEnabledAnalysis"):
                return SimpleNamespace(output="nil", errors=[])
            return super().execute_skill(skill, timeout=timeout)

    with pytest.raises(RuntimeError, match="no enabled analyses"):
        read_saved_setup(EmptyAnalysisClient(), "fnxSession7")


def test_reads_per_test_log_status_without_inferring_success_from_global_done(tmp_path: Path) -> None:
    history_root = tmp_path / "Interactive.7"
    dc_log = history_root / "1" / "dc_op" / "psf" / "logStatus"
    hb_log = history_root / "psf" / "hb_1tone" / "psf" / "logStatus"
    dc_log.parent.mkdir(parents=True)
    hb_log.parent.mkdir(parents=True)
    dc_log.write_text("time\tdc\tPASS\n", encoding="utf-8")
    hb_log.write_text("time\thb\tFAIL\n", encoding="utf-8")

    statuses = read_history_test_statuses(str(history_root / "psf" / "hb_1tone"), "Interactive.7")

    assert statuses["dc_op"]["status"] == "passed"
    assert statuses["hb_1tone"]["status"] == "failed"


def test_rejects_history_that_does_not_match_saved_enabled_tests() -> None:
    with pytest.raises(RuntimeError, match="does not contain exactly the saved enabled tests"):
        _require_exact_test_history(
            history="Interactive.8",
            expected_tests=["ac_transfer"],
            results={"tests": {"dc_op": "()"}},
            test_statuses={"dc_op": {"status": "passed"}},
        )
