"""Arm 587: a record's stated baseline is not above the total it reports."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

CHECKER = Path(__file__).resolve().parents[1] / "scripts/check_release_state.py"


@pytest.fixture(scope="module")
def arm():
    spec = importlib.util.spec_from_file_location("checker_under_test", CHECKER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module._a_baseline_count_is_not_above_the_total_unbound


def _tree(tmp_path: Path, record=None, raw=None) -> Path:
    gate = tmp_path / "benchmarks/results/gates/000001"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "pytest.json").write_text(
        raw if raw is not None else json.dumps(record), encoding="utf-8"
    )
    return tmp_path


def test_a_baseline_below_the_total_passes(arm, tmp_path):
    assert arm(_tree(tmp_path, {"baseline_before_this_cycle": 326, "passed": 327})) == []


def test_a_baseline_equal_to_the_total_passes(arm, tmp_path):
    assert arm(_tree(tmp_path, {"baseline_before_this_cycle": 400, "passed": 400})) == []


def test_a_baseline_above_the_total_breaks(arm, tmp_path):
    bad = arm(_tree(tmp_path, {"baseline_before_this_cycle": 900, "passed": 890}))
    assert len(bad) == 1
    assert "900" in bad[0] and "890" in bad[0]


def test_the_break_names_the_run_it_was_read_from(arm, tmp_path):
    root = _tree(tmp_path, {"baseline_before_this_cycle": 5, "passed": 4})
    assert "gates/000001/pytest.json" in arm(root)[0]


def test_the_break_says_the_suite_shrank(arm, tmp_path):
    root = _tree(tmp_path, {"baseline_before_this_cycle": 5, "passed": 4})
    assert "shrank" in arm(root)[0]


def test_a_record_without_the_scalar_is_not_judged(arm, tmp_path):
    assert arm(_tree(tmp_path, {"passed": 4})) == []


def test_a_record_without_the_total_is_not_judged(arm, tmp_path):
    assert arm(_tree(tmp_path, {"baseline_before_this_cycle": 5})) == []


def test_a_scalar_that_is_not_an_integer_is_not_judged(arm, tmp_path):
    assert arm(_tree(tmp_path, {"baseline_before_this_cycle": "5", "passed": 4})) == []


def test_a_boolean_scalar_is_not_judged(arm, tmp_path):
    assert arm(_tree(tmp_path, {"baseline_before_this_cycle": True, "passed": 0})) == []


def test_a_boolean_total_is_not_judged(arm, tmp_path):
    assert arm(_tree(tmp_path, {"baseline_before_this_cycle": 1, "passed": False})) == []


def test_a_body_that_is_not_an_object_is_not_judged(arm, tmp_path):
    assert arm(_tree(tmp_path, raw="[]")) == []


def test_a_body_that_is_not_json_is_not_judged(arm, tmp_path):
    assert arm(_tree(tmp_path, raw="{not json")) == []


def test_a_tree_without_gates_reports_nothing(arm, tmp_path):
    assert arm(tmp_path) == []


def test_reading_twice_gives_the_same_answer(arm, tmp_path):
    root = _tree(tmp_path, {"baseline_before_this_cycle": 9, "passed": 8})
    assert arm(root) == arm(root)


def test_each_breaking_record_is_reported(arm, tmp_path):
    for name in ("000001", "000002"):
        gate = tmp_path / "benchmarks/results/gates" / name
        gate.mkdir(parents=True)
        (gate / "pytest.json").write_text(
            json.dumps({"baseline_before_this_cycle": 9, "passed": 8}), encoding="utf-8"
        )
    assert len(arm(tmp_path)) == 2


def test_a_clean_record_beside_a_breaking_one_is_not_reported(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates/000002"
    gate.mkdir(parents=True)
    (gate / "pytest.json").write_text(
        json.dumps({"baseline_before_this_cycle": 3, "passed": 9}), encoding="utf-8"
    )
    root = _tree(tmp_path, {"baseline_before_this_cycle": 9, "passed": 8})
    bad = arm(root)
    assert len(bad) == 1 and "gates/000001/pytest.json" in bad[0]


def test_a_zero_total_with_a_zero_baseline_passes(arm, tmp_path):
    assert arm(_tree(tmp_path, {"baseline_before_this_cycle": 0, "passed": 0})) == []


def test_the_arm_reads_the_real_tree_clean(arm):
    assert arm(Path(__file__).resolve().parents[1]) == []
