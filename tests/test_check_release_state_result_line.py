"""Tests for the arm that makes a receipt's quoted result line its passed count."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_quoted_result_line_is_the_passed_count_beside_it_unbound"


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


def _receipt(tmp_path: Path, run: str = "111111", name: str = "no_gate.json",
             **block) -> Path:
    gates = tmp_path / "benchmarks" / "results" / "gates" / run
    gates.mkdir(parents=True, exist_ok=True)
    body = {"run_id": run, "test_suite": dict(block)}
    (gates / name).write_text(json.dumps(body), encoding="utf-8")
    return tmp_path


def test_a_line_carrying_the_count_beside_it_is_silent(arm, tmp_path):
    assert arm(_receipt(tmp_path, result="5290 passed, 1 warning in 497s",
                        passed=5290)) == []


def test_a_line_under_a_different_count_breaks(arm, tmp_path):
    assert len(arm(_receipt(tmp_path, result="5290 passed, 1 warning in 497s",
                            passed=5273))) == 1


def test_the_break_names_the_run(arm, tmp_path):
    assert "111111" in arm(_receipt(tmp_path, result="5290 passed", passed=5273))[0]


def test_the_break_names_the_file(arm, tmp_path):
    assert "no_gate.json" in arm(_receipt(tmp_path, result="5290 passed", passed=5273))[0]


def test_the_break_names_both_counts(arm, tmp_path):
    message = arm(_receipt(tmp_path, result="5290 passed", passed=5273))[0]
    assert "5290" in message and "5273" in message


def test_a_line_with_failures_still_carries_its_passed_count(arm, tmp_path):
    assert arm(_receipt(tmp_path, result="3 failed, 921 passed, 1 warning",
                        passed=921)) == []


def test_a_line_where_the_passed_count_is_not_leading_is_skipped(arm, tmp_path):
    assert arm(_receipt(tmp_path, result="3 failed, 921 passed", passed=921)) == []


def test_a_block_without_a_line_is_skipped(arm, tmp_path):
    assert arm(_receipt(tmp_path, passed=5273)) == []


def test_a_line_that_is_not_a_string_is_skipped(arm, tmp_path):
    assert arm(_receipt(tmp_path, result=5290, passed=5273)) == []


def test_a_count_that_is_not_an_integer_is_skipped(arm, tmp_path):
    assert arm(_receipt(tmp_path, result="5290 passed", passed="5273")) == []


def test_a_count_that_is_a_boolean_is_skipped(arm, tmp_path):
    assert arm(_receipt(tmp_path, result="1 passed", passed=True)) == []


def test_a_line_with_no_count_is_skipped(arm, tmp_path):
    assert arm(_receipt(tmp_path, result="not run: no file changed", passed=5273)) == []


def test_a_block_nested_in_a_list_is_read(arm, tmp_path):
    gates = tmp_path / "benchmarks" / "results" / "gates" / "111111"
    gates.mkdir(parents=True)
    body = {"run_id": "111111",
            "proposal_lanes": [{"result": "5290 passed", "passed": 5273}]}
    (gates / "pytest.json").write_text(json.dumps(body), encoding="utf-8")
    assert len(arm(tmp_path)) == 1


def test_a_receipt_that_is_not_an_object_is_skipped(arm, tmp_path):
    gates = tmp_path / "benchmarks" / "results" / "gates" / "111111"
    gates.mkdir(parents=True)
    (gates / "no_gate.json").write_text("null", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_tree_without_a_gates_directory_is_silent(arm, tmp_path):
    (tmp_path / "benchmarks").mkdir()
    assert arm(tmp_path) == []


def test_two_receipts_are_both_read(arm, tmp_path):
    root = _receipt(tmp_path, result="5290 passed", passed=5273)
    other = root / "benchmarks" / "results" / "gates" / "222222"
    other.mkdir(parents=True)
    (other / "gate.json").write_text(
        json.dumps({"test_suite": {"result": "10 passed", "passed": 9}}),
        encoding="utf-8")
    assert len(arm(root)) == 2


def test_the_arm_is_wired_both_ways_and_carries_its_message(arm, tmp_path):
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert (
        "    bad_quoted_result_line_is_the_passed_count_beside_it = "
        "_quoted_result_line_is_the_passed_count_beside_it_unbound(root)\n"
    ) in source
    assert "a receipt's quoted result line is not the passed count it files: " in source
    assert arm(_receipt(tmp_path, result="5290 passed", passed=5290)) == []
