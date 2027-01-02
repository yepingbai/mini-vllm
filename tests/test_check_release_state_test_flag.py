"""Tests for the arm that makes a row's test square the verdict its suite records."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_test_flag_is_the_verdict_its_own_suite_records_unbound"


def _module():
    spec = importlib.util.spec_from_file_location(
        "release_state_under_test", ROOT / "scripts" / "check_release_state.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def arm():
    return getattr(_module(), ARM)


def _row(tmp_path: Path, run: str = "111111", failed=0, square=True,
         suite=True, gates=True) -> Path:
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    body = {"run_id": run}
    if suite:
        body["test_suite"] = {"failed": failed, "files": 1, "passed": 1}
    if gates:
        body["gates"] = {"G1_tests": square}
    (ledger / f"{run}.json").write_text(json.dumps(body), encoding="utf-8")
    return tmp_path


def test_a_clean_suite_under_a_true_square_is_silent(arm, tmp_path):
    assert arm(_row(tmp_path)) == []


def test_a_red_suite_under_a_false_square_is_silent(arm, tmp_path):
    assert arm(_row(tmp_path, failed=3, square=False)) == []


def test_a_clean_suite_under_a_false_square_breaks(arm, tmp_path):
    assert len(arm(_row(tmp_path, failed=0, square=False))) == 1


def test_the_break_names_the_run(arm, tmp_path):
    assert "111111" in arm(_row(tmp_path, failed=0, square=False))[0]


def test_the_break_names_the_failure_count(arm, tmp_path):
    assert "0 failed" in arm(_row(tmp_path, failed=0, square=False))[0]


def test_a_red_suite_under_a_true_square_breaks(arm, tmp_path):
    assert len(arm(_row(tmp_path, failed=2, square=True))) == 1


def test_a_row_without_a_suite_is_skipped(arm, tmp_path):
    assert arm(_row(tmp_path, square=False, suite=False)) == []


def test_a_row_without_gates_is_skipped(arm, tmp_path):
    assert arm(_row(tmp_path, square=False, gates=False)) == []


def test_a_non_integer_failure_count_is_skipped(arm, tmp_path):
    assert arm(_row(tmp_path, failed="0", square=False)) == []


def test_a_boolean_failure_count_is_skipped(arm, tmp_path):
    assert arm(_row(tmp_path, failed=True, square=False)) == []


def test_a_square_that_is_neither_bool_is_skipped(arm, tmp_path):
    assert arm(_row(tmp_path, failed=0, square=None)) == []


def test_a_grandfathered_row_is_silent(arm, tmp_path):
    assert arm(_row(tmp_path, run="110539", failed=0, square=False)) == []


def test_a_ledger_row_that_is_not_an_object_is_skipped(arm, tmp_path):
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "111111.json").write_text("null", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_tree_without_a_ledger_is_silent(arm, tmp_path):
    (tmp_path / "benchmarks").mkdir()
    assert arm(tmp_path) == []


def test_the_grandfather_set_holds_only_its_one_id(arm):
    mod = _module()
    assert mod.TEST_FLAG_GRANDFATHERED == frozenset({"110539"})


def test_every_archived_row_is_silent(arm):
    assert arm(ROOT) == []


def test_the_arm_is_wired_both_ways_and_carries_its_message(arm, tmp_path):
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert (
        "    bad_test_flag_is_the_verdict_its_own_suite_records = "
        "_test_flag_is_the_verdict_its_own_suite_records_unbound(root)\n"
    ) in source
    assert "a row's test square is not the verdict its suite records: " in source
    assert arm(_row(tmp_path)) == []
