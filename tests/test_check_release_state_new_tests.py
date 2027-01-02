"""Tests for the arm that makes a pytest record's new-test count the growth it reports."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_pytest_new_tests_are_the_growth_it_reports_unbound"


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


def _record(tmp_path: Path, run: str = "111111", **fields) -> Path:
    gates = tmp_path / "benchmarks" / "results" / "gates" / run
    gates.mkdir(parents=True, exist_ok=True)
    body = {"run_id": run}
    body.update(fields)
    (gates / "pytest.json").write_text(json.dumps(body), encoding="utf-8")
    return tmp_path


def test_a_growth_equal_to_the_new_count_is_silent(arm, tmp_path):
    assert arm(_record(tmp_path, new_tests=17, baseline=5273, passed=5290)) == []


def test_a_growth_above_the_new_count_breaks(arm, tmp_path):
    assert len(arm(_record(tmp_path, new_tests=12, baseline=5273, passed=5290))) == 1


def test_a_growth_below_the_new_count_breaks(arm, tmp_path):
    assert len(arm(_record(tmp_path, new_tests=20, baseline=5273, passed=5290))) == 1


def test_no_growth_under_a_zero_count_is_silent(arm, tmp_path):
    assert arm(_record(tmp_path, new_tests=0, baseline=3789, passed=3789)) == []


def test_a_pass_with_no_new_tests_breaks(arm, tmp_path):
    assert len(arm(_record(tmp_path, new_tests=0, baseline=3789, passed=3790))) == 1


def test_the_break_names_the_run(arm, tmp_path):
    assert "111111" in arm(_record(tmp_path, new_tests=12, baseline=5273, passed=5290))[0]


def test_the_break_names_the_counts_it_compared(arm, tmp_path):
    message = arm(_record(tmp_path, new_tests=12, baseline=5273, passed=5290))[0]
    assert "5273" in message and "5290" in message and "17" in message


def test_a_baseline_block_carrying_passed_is_read(arm, tmp_path):
    root = _record(tmp_path, new_tests=17, baseline={"files": 333, "passed": 5273},
                   passed=5290)
    assert arm(root) == []


def test_a_baseline_block_that_disagrees_breaks(arm, tmp_path):
    root = _record(tmp_path, new_tests=12, baseline={"files": 333, "passed": 5273},
                   passed=5290)
    assert len(arm(root)) == 1


def test_a_record_without_a_new_count_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, baseline=5273, passed=5290)) == []


def test_a_new_count_that_is_a_string_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, new_tests="17", baseline=5273, passed=5290)) == []


def test_a_new_count_that_is_a_boolean_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, new_tests=True, baseline=5273, passed=5290)) == []


def test_a_baseline_of_neither_spelling_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, new_tests=17, baseline=[5273], passed=5290)) == []


def test_a_baseline_block_without_a_passed_count_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, new_tests=17, baseline={"files": 333}, passed=5290)) == []


def test_a_record_without_a_passed_count_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, new_tests=17, baseline=5273)) == []


def test_a_record_that_is_not_an_object_is_skipped(arm, tmp_path):
    gates = tmp_path / "benchmarks" / "results" / "gates" / "111111"
    gates.mkdir(parents=True)
    (gates / "pytest.json").write_text("null", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_arm_is_wired_both_ways_and_carries_its_message(arm, tmp_path):
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert (
        "    bad_pytest_new_tests_are_the_growth_it_reports = "
        "_pytest_new_tests_are_the_growth_it_reports_unbound(root)\n"
    ) in source
    assert "a pytest record's new-test count is not the growth it reports: " in source
    assert arm(_record(tmp_path, new_tests=17, baseline=5273, passed=5290)) == []
