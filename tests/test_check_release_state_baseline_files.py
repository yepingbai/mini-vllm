"""Tests for the arm that carries the scope size from one round to the next."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_pytest_baseline_files_are_the_previous_round_suite_unbound"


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


def _tree(tmp_path: Path, rounds) -> Path:
    """rounds: list of (run, created_at, files, baseline_files)."""
    gates = tmp_path / "benchmarks" / "results" / "gates"
    ledger = tmp_path / "benchmarks" / "ledger"
    for run, at, files, base in rounds:
        g = gates / run
        g.mkdir(parents=True, exist_ok=True)
        ledger.mkdir(parents=True, exist_ok=True)
        (ledger / f"{run}.json").write_text(json.dumps({"run_id": run, "created_at": at}), encoding="utf-8")
        doc = {"run_id": run, "files": files}
        if base is not None:
            doc["baseline"] = {"files": base, "passed": 100}
        (g / "pytest.json").write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def test_a_carried_scope_size_is_silent(arm, tmp_path):
    rounds = [("111111", "2026-01-01T00:00:00+08:00", 10, None),
              ("222222", "2026-01-01T00:10:00+08:00", 11, 10)]
    assert arm(_tree(tmp_path, rounds)) == []


def test_a_third_round_carrying_the_second_is_silent(arm, tmp_path):
    rounds = [("111111", "2026-01-01T00:00:00+08:00", 10, None),
              ("222222", "2026-01-01T00:10:00+08:00", 11, 10),
              ("333333", "2026-01-01T00:20:00+08:00", 12, 11)]
    assert arm(_tree(tmp_path, rounds)) == []


def test_a_baseline_that_skips_a_round_breaks(arm, tmp_path):
    rounds = [("111111", "2026-01-01T00:00:00+08:00", 10, None),
              ("222222", "2026-01-01T00:10:00+08:00", 11, 10),
              ("333333", "2026-01-01T00:20:00+08:00", 12, 10)]
    bad = arm(_tree(tmp_path, rounds))
    assert len(bad) == 1 and "333333" in bad[0]


def test_the_break_states_both_counts(arm, tmp_path):
    rounds = [("111111", "2026-01-01T00:00:00+08:00", 10, None),
              ("222222", "2026-01-01T00:10:00+08:00", 11, 10),
              ("333333", "2026-01-01T00:20:00+08:00", 12, 10)]
    bad = arm(_tree(tmp_path, rounds))[0]
    assert "10" in bad and "11" in bad


def test_a_first_round_with_a_baseline_is_silent(arm, tmp_path):
    rounds = [("111111", "2026-01-01T00:00:00+08:00", 10, 9)]
    assert arm(_tree(tmp_path, rounds)) == []


def test_a_round_without_a_baseline_is_skipped(arm, tmp_path):
    rounds = [("111111", "2026-01-01T00:00:00+08:00", 10, None),
              ("222222", "2026-01-01T00:10:00+08:00", 11, None)]
    assert arm(_tree(tmp_path, rounds)) == []


def test_a_baseline_without_a_file_count_is_skipped(arm, tmp_path):
    root = _tree(tmp_path, [("111111", "2026-01-01T00:00:00+08:00", 10, None)])
    g = root / "benchmarks" / "results" / "gates" / "222222"
    g.mkdir(parents=True)
    (root / "benchmarks" / "ledger" / "222222.json").write_text(
        json.dumps({"created_at": "2026-01-01T00:10:00+08:00"}), encoding="utf-8")
    (g / "pytest.json").write_text(json.dumps({"files": 11, "baseline": {"passed": 100}}), encoding="utf-8")
    assert arm(root) == []


def test_a_non_integer_baseline_is_skipped(arm, tmp_path):
    rounds = [("111111", "2026-01-01T00:00:00+08:00", 10, None),
              ("222222", "2026-01-01T00:10:00+08:00", 11, "10")]
    assert arm(_tree(tmp_path, rounds)) == []


def test_a_boolean_baseline_is_skipped(arm, tmp_path):
    rounds = [("111111", "2026-01-01T00:00:00+08:00", 10, None),
              ("222222", "2026-01-01T00:10:00+08:00", 11, True)]
    assert arm(_tree(tmp_path, rounds)) == []


def test_a_predecessor_without_a_count_breaks_the_chain(arm, tmp_path):
    rounds = [("111111", "2026-01-01T00:00:00+08:00", None, None),
              ("222222", "2026-01-01T00:10:00+08:00", 11, 10)]
    assert arm(_tree(tmp_path, rounds)) == []


def test_a_record_that_is_not_an_object_is_skipped(arm, tmp_path):
    root = _tree(tmp_path, [("111111", "2026-01-01T00:00:00+08:00", 10, None)])
    g = root / "benchmarks" / "results" / "gates" / "222222"
    g.mkdir(parents=True)
    (g / "pytest.json").write_text("null", encoding="utf-8")
    assert arm(root) == []


def test_a_tree_without_gates_is_silent(arm, tmp_path):
    (tmp_path / "benchmarks").mkdir()
    assert arm(tmp_path) == []


def test_an_undated_round_sorts_last(arm, tmp_path):
    rounds = [("111111", "2026-01-01T00:00:00+08:00", 10, None),
              ("222222", "2026-01-01T00:10:00+08:00", 11, 10),
              ("333333", "", 12, 10)]
    root = _tree(tmp_path, rounds)
    (root / "benchmarks" / "ledger" / "333333.json").write_text(
        json.dumps({"run_id": "333333"}), encoding="utf-8")
    bad = arm(root)
    assert len(bad) == 1 and "333333" in bad[0]


def test_a_grandfathered_round_is_silent(arm, tmp_path):
    rounds = [("111111", "2026-01-01T00:00:00+08:00", 10, None),
              ("222222", "2026-01-01T00:10:00+08:00", 11, 10),
              ("213804", "2026-01-01T00:20:00+08:00", 12, 10)]
    assert arm(_tree(tmp_path, rounds)) == []


def test_the_grandfather_set_holds_the_measured_round(arm):
    assert _module().PYTEST_BASELINE_FILES_GRANDFATHERED == frozenset({"213804"})


def test_the_archive_holds_no_break(arm):
    assert arm(ROOT) == []


def test_the_arm_is_wired_both_ways_and_carries_its_message(arm, tmp_path):
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert (
        "    bad_pytest_baseline_files_are_the_previous_round_suite = "
        "_pytest_baseline_files_are_the_previous_round_suite_unbound(root)\n"
    ) in source
    assert "a round starts from a scope size the round before it did not run: " in source
    rounds = [("111111", "2026-01-01T00:00:00+08:00", 10, None),
              ("222222", "2026-01-01T00:10:00+08:00", 11, 10)]
    assert arm(_tree(tmp_path, rounds)) == []
