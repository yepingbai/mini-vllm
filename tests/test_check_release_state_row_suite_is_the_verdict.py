"""Tests for the arm that compares a row's suite counts with its own verdict."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_row_suite_is_the_verdict_beside_its_receipt_unbound"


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


def _row(**kw):
    base = {
        "run_id": "111111",
        "gate_artifact": "benchmarks/results/gates/111111/no_gate.json",
        "test_suite": {"files": 311, "passed": 4899, "failed": 0},
    }
    base.update(kw)
    return base


def _verdict(**kw):
    base = {"test_suite": {"files": 311, "passed": 4899, "failed": 0}}
    base.update(kw)
    return base


def _tree(tmp_path: Path, run: str = "111111", row=None, verdict=None) -> Path:
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    if row is not None:
        (ledger / f"{run}.json").write_text(json.dumps(row), encoding="utf-8")
    if verdict is not None:
        (gate / "no_gate.json").write_text(json.dumps(verdict), encoding="utf-8")
    return tmp_path


def test_equal_counts_are_silent(arm, tmp_path):
    assert arm(_tree(tmp_path, row=_row(), verdict=_verdict())) == []


def test_a_round_without_a_report_is_still_compared(arm, tmp_path):
    # no pytest.json anywhere: the row and its verdict are the only two records
    assert arm(_tree(tmp_path, row=_row(), verdict=_verdict())) == []


def test_a_passed_mismatch_breaks(arm, tmp_path):
    root = _tree(tmp_path, row=_row(test_suite={"passed": 3235}),
                 verdict=_verdict(test_suite={"passed": 3217}))
    bad = arm(root)
    assert len(bad) == 1 and "111111" in bad[0]


def test_the_break_names_the_key_and_both_numbers(arm, tmp_path):
    root = _tree(tmp_path, row=_row(test_suite={"passed": 3235}),
                 verdict=_verdict(test_suite={"passed": 3217}))
    bad = arm(root)[0]
    assert "test_suite.passed=3235" in bad and "3217" in bad


def test_a_files_mismatch_breaks(arm, tmp_path):
    root = _tree(tmp_path, row=_row(test_suite={"files": 311}),
                 verdict=_verdict(test_suite={"files": 312}))
    assert len(arm(root)) == 1


def test_a_failed_mismatch_breaks(arm, tmp_path):
    root = _tree(tmp_path, row=_row(test_suite={"failed": 1}),
                 verdict=_verdict(test_suite={"failed": 0}))
    assert len(arm(root)) == 1


def test_every_disagreeing_key_is_reported(arm, tmp_path):
    root = _tree(tmp_path, row=_row(test_suite={"files": 1, "passed": 2, "failed": 3}),
                 verdict=_verdict(test_suite={"files": 9, "passed": 9, "failed": 9}))
    assert len(arm(root)) == 3


def test_a_directory_without_a_ledger_is_silent(arm, tmp_path):
    (tmp_path / "benchmarks").mkdir()
    assert arm(tmp_path) == []


def test_a_row_without_a_suite_is_skipped(arm, tmp_path):
    row = _row()
    del row["test_suite"]
    assert arm(_tree(tmp_path, row=row, verdict=_verdict())) == []


def test_a_row_without_a_pointer_is_skipped(arm, tmp_path):
    row = _row()
    del row["gate_artifact"]
    assert arm(_tree(tmp_path, row=row, verdict=_verdict())) == []


def test_a_verdict_that_is_absent_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, row=_row())) == []


def test_a_verdict_without_a_suite_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, row=_row(), verdict={"kind": "no_gate"})) == []


def test_a_suite_that_is_not_an_object_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, row=_row(test_suite=["311"]), verdict=_verdict())) == []


def test_a_boolean_is_not_a_count(arm, tmp_path):
    root = _tree(tmp_path, row=_row(test_suite={"passed": True}),
                 verdict=_verdict(test_suite={"passed": 1}))
    assert arm(root) == []


def test_a_string_is_not_a_count(arm, tmp_path):
    root = _tree(tmp_path, row=_row(test_suite={"passed": "4899"}),
                 verdict=_verdict(test_suite={"passed": 4899}))
    assert arm(root) == []


def test_a_foreign_receipt_row_is_grandfathered(arm, tmp_path):
    root = _tree(tmp_path, run="160133",
                 row=_row(run_id="160133",
                          gate_artifact="benchmarks/results/gates/160133/no_gate.json",
                          test_suite={"passed": 3235}),
                 verdict=_verdict(test_suite={"passed": 3217}))
    assert arm(root) == []


def test_the_arm_is_wired_both_ways_and_carries_its_message(arm, tmp_path):
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "    bad_row_suite_is_the_verdict_beside_its_receipt = _row_suite_is_the_verdict_beside_its_receipt_unbound(root)\n" in source
    assert "a row files suite counts its verdict does not: " in source
    assert "ROW_SUITE_ECHO_GRANDFATHERED = LEDGER_FOREIGN_RECEIPT_GRANDFATHERED\n" in source
    assert _module().ROW_SUITE_ECHO_GRANDFATHERED >= {"160133", "162206", "163340"}
    assert arm(_tree(tmp_path, row=_row(), verdict=_verdict())) == []
