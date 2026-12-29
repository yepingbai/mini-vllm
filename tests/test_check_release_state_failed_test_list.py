"""Arm 605: a pytest record lists as many failed tests as it counts."""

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
    return checked._a_failed_test_list_names_the_count_it_reports_unbound


def _record(tmp_path: Path, payload, run="000001"):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "pytest.json").write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def test_no_failure_and_no_name_passes(arm, tmp_path):
    assert arm(_record(tmp_path, {"failed": 0, "failed_tests": []})) == []


def test_one_failure_and_one_name_passes(arm, tmp_path):
    assert arm(_record(tmp_path, {"failed": 1, "failed_tests": ["tests/test_a.py::test_b"]})) == []


def test_two_failures_and_two_names_pass(arm, tmp_path):
    names = ["tests/test_a.py::test_b", "tests/test_c.py::test_d"]
    assert arm(_record(tmp_path, {"failed": 2, "failed_tests": names})) == []


def test_a_count_of_one_with_no_name_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, {"failed": 1, "failed_tests": []}))
    assert len(bad) == 1
    assert "names 0 case(s) beside failed=1" in bad[0]


def test_a_count_of_zero_with_a_name_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, {"failed": 0, "failed_tests": ["tests/test_a.py::test_b"]}))
    assert len(bad) == 1
    assert "beside failed=0" in bad[0]


def test_two_names_beside_one_count_break(arm, tmp_path):
    bad = arm(_record(tmp_path, {"failed": 1, "failed_tests": ["a", "b"]}))
    assert len(bad) == 1


def test_three_names_beside_two_counts_break(arm, tmp_path):
    bad = arm(_record(tmp_path, {"failed": 2, "failed_tests": ["a", "b", "c"]}))
    assert len(bad) == 1


def test_the_message_names_the_run(arm, tmp_path):
    bad = arm(_record(tmp_path, {"failed": 3, "failed_tests": []}, run="121212"))
    assert "121212/pytest.json" in bad[0]


def test_a_record_without_the_list_is_not_judged(arm, tmp_path):
    assert arm(_record(tmp_path, {"failed": 2, "passed": 10})) == []


def test_a_record_without_the_count_is_not_judged(arm, tmp_path):
    assert arm(_record(tmp_path, {"failed_tests": ["a"]})) == []


def test_a_null_count_is_not_judged(arm, tmp_path):
    assert arm(_record(tmp_path, {"failed": None, "failed_tests": ["a"]})) == []


def test_a_boolean_count_is_not_judged(arm, tmp_path):
    assert arm(_record(tmp_path, {"failed": True, "failed_tests": ["a"]})) == []


def test_a_list_of_the_wrong_type_is_not_judged(arm, tmp_path):
    assert arm(_record(tmp_path, {"failed": 1, "failed_tests": "tests/test_a.py"})) == []


def test_a_json_document_that_is_not_an_object_is_skipped(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates" / "000001"
    gate.mkdir(parents=True)
    (gate / "pytest.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_tree_without_gates_passes(arm, tmp_path):
    assert arm(tmp_path) == []


def test_two_records_report_both_breaks(arm, tmp_path):
    _record(tmp_path, {"failed": 1, "failed_tests": []}, run="000001")
    _record(tmp_path, {"failed": 0, "failed_tests": ["a"]}, run="000002")
    bad = arm(tmp_path)
    assert len(bad) == 2


def test_an_empty_list_beside_zero_in_one_run_and_a_name_in_another(arm, tmp_path):
    _record(tmp_path, {"failed": 0, "failed_tests": []}, run="000001")
    _record(tmp_path, {"failed": 1, "failed_tests": ["a"]}, run="000002")
    assert arm(tmp_path) == []


def test_the_arm_is_named_in_the_report(arm):
    source = CHECKER.read_text(encoding="utf-8")
    assert "bad_a_failed_test_list_names_the_count_it_reports," in source
    assert arm.__name__.endswith("_unbound")
