"""Tests for the arm that keeps a round's baseline a suite the archive ran."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_pytest_baseline_is_a_suite_the_archive_recorded_unbound"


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


def _receipt(passed: int, baseline: int | None = None) -> dict:
    doc: dict = {"run_id": "1", "passed": passed}
    if baseline is not None:
        doc["baseline"] = {"files": 1, "passed": baseline}
    return doc


def _tree(tmp_path: Path, rounds) -> Path:
    """Build gate dirs; ``rounds`` is a list of (run, clock, receipt)."""
    gates = tmp_path / "benchmarks" / "results" / "gates"
    ledger = tmp_path / "benchmarks" / "ledger"
    gates.mkdir(parents=True, exist_ok=True)
    ledger.mkdir(parents=True, exist_ok=True)
    for run, clock, doc in rounds:
        gate = gates / run
        gate.mkdir(parents=True, exist_ok=True)
        (gate / "pytest.json").write_text(json.dumps(doc), encoding="utf-8")
        if clock is not None:
            (ledger / f"{run}.json").write_text(
                json.dumps({"run_id": run, "created_at": clock}), encoding="utf-8"
            )
    return tmp_path


EARLY = "2026-12-01T10:00:00+08:00"
LATE = "2026-12-02T10:00:00+08:00"


def test_a_recorded_baseline_is_silent(arm, tmp_path):
    root = _tree(tmp_path, [("000001", EARLY, _receipt(10)), ("000002", LATE, _receipt(11, 10))])
    assert arm(root) == []


def test_an_invented_baseline_breaks(arm, tmp_path):
    root = _tree(tmp_path, [("000001", EARLY, _receipt(10)), ("000002", LATE, _receipt(11, 99))])
    bad = arm(root)
    assert len(bad) == 1 and "000002" in bad[0]


def test_the_break_names_the_count(arm, tmp_path):
    root = _tree(tmp_path, [("000001", EARLY, _receipt(10)), ("000002", LATE, _receipt(11, 99))])
    assert "99" in arm(root)[0]


def test_a_round_cannot_borrow_its_own_count(arm, tmp_path):
    root = _tree(tmp_path, [("000002", LATE, _receipt(500, 500))])
    assert len(arm(root)) == 1


def test_the_clock_order_decides_which_counts_are_earlier(arm, tmp_path):
    # Lexically 000001 sorts first, but by clock it runs last: 000009 measured 30
    # earlier, so 000001 may start from it.
    root = _tree(tmp_path, [("000009", EARLY, _receipt(30)), ("000001", LATE, _receipt(31, 30))])
    assert arm(root) == []


def test_a_later_round_may_start_from_an_earlier_count(arm, tmp_path):
    root = _tree(tmp_path, [("000001", EARLY, _receipt(30)), ("000009", LATE, _receipt(31, 30))])
    assert arm(root) == []


def test_a_receipt_without_a_baseline_is_skipped(arm, tmp_path):
    root = _tree(tmp_path, [("000001", EARLY, _receipt(10))])
    assert arm(root) == []


def test_a_baseline_without_a_count_is_skipped(arm, tmp_path):
    doc = {"passpassed": 1, "passed": 10, "baseline": {"files": 3}}
    assert arm(_tree(tmp_path, [("000001", EARLY, doc)])) == []


def test_a_baseline_that_is_not_an_object_is_skipped(arm, tmp_path):
    doc = {"passed": 10, "baseline": [1, 2]}
    assert arm(_tree(tmp_path, [("000001", EARLY, doc)])) == []


def test_a_baseline_count_that_is_not_an_integer_is_skipped(arm, tmp_path):
    doc = {"passed": 10, "baseline": {"passed": "10"}}
    assert arm(_tree(tmp_path, [("000001", EARLY, doc)])) == []


def test_a_bool_is_not_a_count(arm, tmp_path):
    doc = {"passed": 10, "baseline": {"passed": True}}
    assert arm(_tree(tmp_path, [("000001", EARLY, doc)])) == []


def test_a_receipt_that_is_not_an_object_is_skipped(arm, tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "000001"
    gate.mkdir(parents=True)
    (gate / "pytest.json").write_text("[1]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_tree_without_gate_dirs_is_silent(arm, tmp_path):
    (tmp_path / "benchmarks").mkdir()
    assert arm(tmp_path) == []


def test_a_round_without_a_ledger_row_is_read_last(arm, tmp_path):
    # The undated round carries 500, but it sorts after the dated one, so a dated
    # round cannot borrow that count.
    root = _tree(tmp_path, [("000001", None, _receipt(500)), ("000002", EARLY, _receipt(11, 500))])
    bad = arm(root)
    assert len(bad) == 1 and "000002" in bad[0]


def test_two_invented_baselines_are_both_reported(arm, tmp_path):
    root = _tree(tmp_path, [("000001", EARLY, _receipt(10, 70)), ("000002", LATE, _receipt(11, 99))])
    assert len(arm(root)) == 2


def test_the_grandfather_set_holds_the_measured_rounds(arm):
    assert _module().PYTEST_BASELINE_GRANDFATHERED >= {"065835", "071611", "115511"}


def test_the_arm_is_wired_both_ways_and_carries_its_message(arm, tmp_path):
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert (
        "    bad_pytest_baseline_is_a_suite_the_archive_recorded = "
        "_pytest_baseline_is_a_suite_the_archive_recorded_unbound(root)\n"
    ) in source
    assert "a round starts from a suite no earlier round recorded: " in source
    assert arm(_tree(tmp_path, [("000001", EARLY, _receipt(10))])) == []
