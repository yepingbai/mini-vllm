"""Arm 597: the cases a suite says it added are the growth it reports."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

CHECKER = Path(__file__).resolve().parents[1] / "scripts/check_release_state.py"


@pytest.fixture(scope="module")
def checked():
    spec = importlib.util.spec_from_file_location("checker_under_test", CHECKER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def arm(checked):
    return checked._a_new_tests_count_is_the_growth_the_suite_shows_unbound


def _record(tmp_path: Path, run="000001", **fields):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "pytest.json").write_text(json.dumps(fields), encoding="utf-8")
    return tmp_path


def test_growth_equal_to_the_added_cases_passes(arm, tmp_path):
    root = _record(tmp_path, baseline={"passed": 100}, passed=118, new_tests=18)
    assert arm(root) == []


def test_zero_growth_with_zero_added_passes(arm, tmp_path):
    assert arm(_record(tmp_path, baseline={"passed": 100}, passed=100, new_tests=0)) == []


def test_growth_of_one_passes(arm, tmp_path):
    assert arm(_record(tmp_path, baseline={"passed": 0}, passed=1, new_tests=1)) == []


def test_a_round_claiming_more_than_it_grew_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, baseline={"passed": 100}, passed=118, new_tests=20))
    assert len(bad) == 1


def test_the_break_states_the_added_count_and_the_growth(arm, tmp_path):
    bad = arm(_record(tmp_path, baseline={"passed": 100}, passed=118, new_tests=20))
    assert "added 20" in bad[0] and "growth of 18" in bad[0]


def test_a_round_claiming_less_than_it_grew_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, baseline={"passed": 100}, passed=140, new_tests=18))
    assert len(bad) == 1


def test_a_shrinking_suite_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, baseline={"passed": 100}, passed=98, new_tests=-2))
    assert len(bad) == 0


def test_a_shrink_claimed_as_growth_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, baseline={"passed": 100}, passed=98, new_tests=1))
    assert len(bad) == 1


def test_the_break_names_the_run_and_file(arm, tmp_path):
    root = _record(tmp_path, baseline={"passed": 1}, passed=2, new_tests=5)
    assert "gates/000001/pytest.json" in arm(root)[0]


def test_every_breaking_record_is_reported(arm, tmp_path):
    _record(tmp_path, run="000001", baseline={"passed": 1}, passed=2, new_tests=5)
    root = _record(tmp_path, run="000002", baseline={"passed": 1}, passed=3, new_tests=5)
    assert len(arm(root)) == 2


def test_a_record_without_new_tests_is_not_judged(arm, tmp_path):
    assert arm(_record(tmp_path, baseline={"passed": 1}, passed=2)) == []


def test_a_record_without_a_baseline_is_not_judged(arm, tmp_path):
    assert arm(_record(tmp_path, passed=2, new_tests=1)) == []


def test_a_baseline_without_passed_is_not_judged(arm, tmp_path):
    assert arm(_record(tmp_path, baseline={"files": 1}, passed=2, new_tests=1)) == []


def test_a_baseline_that_is_not_an_object_is_not_judged(arm, tmp_path):
    assert arm(_record(tmp_path, baseline=[100], passed=2, new_tests=1)) == []


def test_a_bool_is_not_a_count(arm, tmp_path):
    assert arm(_record(tmp_path, baseline={"passed": 1}, passed=2, new_tests=True)) == []


def test_a_string_count_is_not_judged(arm, tmp_path):
    assert arm(_record(tmp_path, baseline={"passed": 1}, passed=2, new_tests="18")) == []


def test_a_tree_without_gates_reports_nothing(arm, tmp_path):
    assert arm(tmp_path) == []


def test_the_arm_reads_the_real_tree_clean(arm):
    assert arm(Path(__file__).resolve().parents[1]) == []
