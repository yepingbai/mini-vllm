"""Tests for the arm that makes a row's accuracy square the verdict its block records."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_accuracy_flag_is_the_verdict_its_own_block_records_unbound"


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


def _row(tmp_path: Path, run: str = "111111", passed=True, square=True,
         block=True, gates=True) -> Path:
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    body = {"run_id": run}
    if block:
        body["accuracy"] = {"passed": passed, "exact": 12, "total": 12}
    if gates:
        body["gates"] = {"G2_accuracy": square}
    (ledger / f"{run}.json").write_text(json.dumps(body), encoding="utf-8")
    return tmp_path


def test_a_passed_block_under_a_ticked_square_is_silent(arm, tmp_path):
    assert arm(_row(tmp_path)) == []


def test_a_failed_block_under_an_unticked_square_is_silent(arm, tmp_path):
    assert arm(_row(tmp_path, passed=False, square=False)) == []


def test_a_passed_block_under_an_unticked_square_breaks(arm, tmp_path):
    assert len(arm(_row(tmp_path, passed=True, square=False))) == 1


def test_the_break_names_the_run(arm, tmp_path):
    assert "111111" in arm(_row(tmp_path, passed=True, square=False))[0]


def test_the_break_names_both_sides(arm, tmp_path):
    message = arm(_row(tmp_path, passed=True, square=False))[0]
    assert "G2_accuracy" in message and "passed=True" in message


def test_a_failed_block_under_a_ticked_square_breaks(arm, tmp_path):
    assert len(arm(_row(tmp_path, passed=False, square=True))) == 1


def test_a_row_without_an_accuracy_block_is_skipped(arm, tmp_path):
    assert arm(_row(tmp_path, square=False, block=False)) == []


def test_a_row_without_gates_is_skipped(arm, tmp_path):
    assert arm(_row(tmp_path, passed=True, square=False, gates=False)) == []


def test_a_null_accuracy_verdict_is_skipped(arm, tmp_path):
    assert arm(_row(tmp_path, passed=None, square=False)) == []


def test_a_non_boolean_square_is_skipped(arm, tmp_path):
    assert arm(_row(tmp_path, passed=True, square=None)) == []


def test_an_accuracy_block_that_is_not_an_object_is_skipped(arm, tmp_path):
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "111111.json").write_text(
        json.dumps({"accuracy": "full", "gates": {"G2_accuracy": False}}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_gates_block_that_is_not_an_object_is_skipped(arm, tmp_path):
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "111111.json").write_text(
        json.dumps({"accuracy": {"passed": True}, "gates": ["G2_accuracy"]}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_ledger_row_that_is_not_an_object_is_skipped(arm, tmp_path):
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "111111.json").write_text("null", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_tree_without_a_ledger_is_silent(arm, tmp_path):
    (tmp_path / "benchmarks").mkdir()
    assert arm(tmp_path) == []


def test_every_archived_row_is_silent(arm):
    assert arm(ROOT) == []


def test_two_rows_are_both_read(arm, tmp_path):
    root = _row(tmp_path)
    ledger = root / "benchmarks" / "ledger"
    (ledger / "222222.json").write_text(
        json.dumps({"accuracy": {"passed": True}, "gates": {"G2_accuracy": False}}), encoding="utf-8")
    assert len(arm(root)) == 1 and "222222" in arm(root)[0]


def test_the_arm_is_wired_both_ways_and_carries_its_message(arm, tmp_path):
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert (
        "    bad_accuracy_flag_is_the_verdict_its_own_block_records = "
        "_accuracy_flag_is_the_verdict_its_own_block_records_unbound(root)\n"
    ) in source
    assert "a row's accuracy square is not the verdict its block records: " in source
    assert arm(_row(tmp_path)) == []
