"""Tests for the arm that makes a receipt's suite size the counts it reports."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_receipt_suite_size_is_the_counts_it_reports_unbound"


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


def test_a_size_equal_to_the_counts_is_silent(arm, tmp_path):
    assert arm(_receipt(tmp_path, suite_size=5324, passed=5324, failed=0)) == []


def test_a_size_above_the_counts_breaks(arm, tmp_path):
    assert len(arm(_receipt(tmp_path, suite_size=5340, passed=5324, failed=0))) == 1


def test_a_size_below_the_counts_breaks(arm, tmp_path):
    assert len(arm(_receipt(tmp_path, suite_size=5320, passed=5324, failed=0))) == 1


def test_the_break_names_the_run(arm, tmp_path):
    assert "111111" in arm(_receipt(tmp_path, suite_size=5340, passed=5324, failed=0))[0]


def test_the_break_names_the_file(arm, tmp_path):
    assert "no_gate.json" in arm(_receipt(tmp_path, suite_size=5340,
                                         passed=5324, failed=0))[0]


def test_the_break_names_the_parts_it_added(arm, tmp_path):
    message = arm(_receipt(tmp_path, suite_size=5340, passed=5324, failed=2))[0]
    assert "5324" in message and "failed 2" in message


def test_all_four_counts_are_added(arm, tmp_path):
    assert arm(_receipt(tmp_path, suite_size=30, passed=25, failed=2,
                        errors=1, skipped=2)) == []


def test_a_failing_run_under_an_equal_size_is_silent(arm, tmp_path):
    assert arm(_receipt(tmp_path, suite_size=100, passed=98, failed=2)) == []


def test_a_gate_receipt_is_read(arm, tmp_path):
    root = _receipt(tmp_path, name="gate.json", suite_size=5340,
                    passed=5324, failed=0)
    assert len(arm(root)) == 1


def test_a_decision_receipt_is_read(arm, tmp_path):
    root = _receipt(tmp_path, name="proposals_decision.json", suite_size=5340,
                    passed=5324, failed=0)
    assert len(arm(root)) == 1


def test_the_rounds_own_pytest_record_is_not_read(arm, tmp_path):
    root = _receipt(tmp_path, name="pytest.json", suite_size=5340,
                    passed=5324, failed=0)
    assert arm(root) == []


def test_a_block_without_a_size_is_skipped(arm, tmp_path):
    assert arm(_receipt(tmp_path, passed=5324, failed=0)) == []


def test_a_size_that_is_a_string_is_skipped(arm, tmp_path):
    assert arm(_receipt(tmp_path, suite_size="5324", passed=1, failed=0)) == []


def test_a_size_that_is_a_boolean_is_skipped(arm, tmp_path):
    assert arm(_receipt(tmp_path, suite_size=True, passed=1, failed=0)) == []


def test_a_block_without_counts_is_skipped(arm, tmp_path):
    assert arm(_receipt(tmp_path, suite_size=5324)) == []


def test_a_receipt_that_is_not_an_object_is_skipped(arm, tmp_path):
    gates = tmp_path / "benchmarks" / "results" / "gates" / "111111"
    gates.mkdir(parents=True)
    (gates / "no_gate.json").write_text("null", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_arm_is_wired_both_ways_and_carries_its_message(arm, tmp_path):
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert (
        "    bad_receipt_suite_size_is_the_counts_it_reports = "
        "_receipt_suite_size_is_the_counts_it_reports_unbound(root)\n"
    ) in source
    assert "a receipt's suite size is not the counts its own block reports: " in source
    assert arm(_receipt(tmp_path, suite_size=5324, passed=5324, failed=0)) == []
