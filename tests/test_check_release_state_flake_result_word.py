"""Arm 602: a flake block that reports a result reports a word."""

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
    return checked._a_flake_block_that_reports_a_result_reports_a_word_unbound


def _record(tmp_path: Path, payload, run="000001", name="no_gate.json"):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / name).write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def test_a_word_result_passes(arm, tmp_path):
    assert arm(_record(tmp_path, {"flake": {"result": "green"}})) == []


def test_an_explained_result_passes(arm, tmp_path):
    root = _record(tmp_path, {"flake": {"result": "one full run this cycle, green"}})
    assert arm(root) == []


def test_a_known_flake_passes(arm, tmp_path):
    root = _record(tmp_path, {"flake": {"known_flake": "105523", "result": "green"}})
    assert arm(root) == []


def test_a_positive_run_count_passes(arm, tmp_path):
    root = _record(tmp_path, {"flake": {"runs_this_cycle": 2, "result": "green"}})
    assert arm(root) == []


def test_a_null_known_flake_passes(arm, tmp_path):
    root = _record(tmp_path, {"flake": {"known_flake": None, "result": "green"}})
    assert arm(root) == []


def test_a_nested_flake_block_is_read(arm, tmp_path):
    root = _record(tmp_path, {"perf": {"flake": {"result": "green"}}})
    assert arm(root) == []


def test_a_flake_in_a_list_is_read(arm, tmp_path):
    root = _record(tmp_path, {"runs": [{"flake": {"result": "green"}}]})
    assert arm(root) == []


def test_an_empty_result_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, {"flake": {"result": ""}}))
    assert len(bad) == 1 and "000001/no_gate.json" in bad[0]


def test_a_null_result_breaks(arm, tmp_path):
    assert len(arm(_record(tmp_path, {"flake": {"result": None}}))) == 1


def test_a_numeric_result_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, {"flake": {"result": 1}}))
    assert len(bad) == 1 and "not a word" in bad[0]


def test_a_blank_known_flake_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, {"flake": {"known_flake": "   ", "result": "green"}}))
    assert len(bad) == 1 and "known_flake" in bad[0]


def test_a_numeric_known_flake_breaks(arm, tmp_path):
    assert len(arm(_record(tmp_path, {"flake": {"known_flake": 105523}}))) == 1


def test_zero_runs_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, {"flake": {"runs_this_cycle": 0}}))
    assert len(bad) == 1 and "positive count" in bad[0]


def test_a_boolean_run_count_breaks(arm, tmp_path):
    assert len(arm(_record(tmp_path, {"flake": {"runs_this_cycle": True}}))) == 1


def test_a_string_run_count_breaks(arm, tmp_path):
    assert len(arm(_record(tmp_path, {"flake": {"runs_this_cycle": "2"}}))) == 1


def test_a_flake_without_a_result_passes(arm, tmp_path):
    assert arm(_record(tmp_path, {"flake": {"runs_this_cycle": 1}})) == []


def test_a_missing_gates_directory_passes(arm, tmp_path):
    assert arm(tmp_path) == []


def test_three_fields_break_at_once(arm, tmp_path):
    root = _record(tmp_path, {"flake": {"result": 0, "known_flake": "", "runs_this_cycle": 0}})
    assert len(arm(root)) == 3
