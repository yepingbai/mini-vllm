"""Tests for the arm that makes a pytest record's suite size the counts it reports."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_pytest_suite_size_is_the_counts_it_reports_unbound"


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


def _record(tmp_path: Path, run: str = "111111", **counts) -> Path:
    gates = tmp_path / "benchmarks" / "results" / "gates" / run
    gates.mkdir(parents=True, exist_ok=True)
    body = {"run_id": run}
    body.update(counts)
    (gates / "pytest.json").write_text(json.dumps(body), encoding="utf-8")
    return tmp_path


def test_a_size_equal_to_passed_plus_failed_is_silent(arm, tmp_path):
    assert arm(_record(tmp_path, suite_size=5273, passed=5273, failed=0)) == []


def test_a_size_above_the_counts_breaks(arm, tmp_path):
    assert len(arm(_record(tmp_path, suite_size=5290, passed=5273, failed=0))) == 1


def test_a_size_below_the_counts_breaks(arm, tmp_path):
    assert len(arm(_record(tmp_path, suite_size=5270, passed=5273, failed=0))) == 1


def test_the_break_names_the_run(arm, tmp_path):
    assert "111111" in arm(_record(tmp_path, suite_size=5270, passed=5273, failed=0))[0]


def test_the_break_names_the_size_and_the_total(arm, tmp_path):
    message = arm(_record(tmp_path, suite_size=5270, passed=5273, failed=0))[0]
    assert "5270" in message and "5273" in message


def test_the_break_names_the_parts_it_added(arm, tmp_path):
    message = arm(_record(tmp_path, suite_size=5270, passed=5270, failed=3))[0]
    assert "passed 5270" in message and "failed 3" in message


def test_all_four_counts_are_added(arm, tmp_path):
    assert arm(_record(tmp_path, suite_size=30, passed=25, failed=2,
                       errors=1, skipped=2)) == []


def test_a_break_with_all_four_counts_is_reported_once(arm, tmp_path):
    assert len(arm(_record(tmp_path, suite_size=30, passed=25, failed=2,
                           errors=2, skipped=2))) == 1


def test_a_record_without_a_size_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, passed=5273, failed=0)) == []


def test_a_size_that_is_a_string_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, suite_size="5273", passed=1, failed=0)) == []


def test_a_size_that_is_a_boolean_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, suite_size=True, passed=1, failed=0)) == []


def test_a_record_without_counts_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, suite_size=5273)) == []


def test_a_count_that_is_a_string_is_not_added(arm, tmp_path):
    assert arm(_record(tmp_path, suite_size=10, passed=10, failed="0")) == []


def test_a_record_that_is_not_an_object_is_skipped(arm, tmp_path):
    gates = tmp_path / "benchmarks" / "results" / "gates" / "111111"
    gates.mkdir(parents=True)
    (gates / "pytest.json").write_text("null", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_tree_without_a_gates_directory_is_silent(arm, tmp_path):
    (tmp_path / "benchmarks").mkdir()
    assert arm(tmp_path) == []


def test_two_records_are_both_read(arm, tmp_path):
    root = _record(tmp_path, suite_size=5290, passed=5273, failed=0)
    other = root / "benchmarks" / "results" / "gates" / "222222"
    other.mkdir(parents=True)
    (other / "pytest.json").write_text(
        json.dumps({"run_id": "222222", "suite_size": 5, "passed": 5, "failed": 0}),
        encoding="utf-8")
    assert len(arm(root)) == 1 and "111111" in arm(root)[0]


def test_the_arm_is_wired_both_ways_and_carries_its_message(arm, tmp_path):
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert (
        "    bad_pytest_suite_size_is_the_counts_it_reports = "
        "_pytest_suite_size_is_the_counts_it_reports_unbound(root)\n"
    ) in source
    assert "a pytest record's suite size is not the counts it reports: " in source
    assert arm(_record(tmp_path, suite_size=10, passed=10, failed=0)) == []
