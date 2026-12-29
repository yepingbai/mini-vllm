"""Arm 604: a lane's number is the number in its file name."""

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
    return checked._a_lane_number_is_the_number_in_its_file_name_unbound


def _lane(tmp_path: Path, payload, name="lane_p3.json", run="000001"):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / name).write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def test_a_matching_number_passes(arm, tmp_path):
    assert arm(_lane(tmp_path, {"lane": 3})) == []


def test_lane_one_passes(arm, tmp_path):
    assert arm(_lane(tmp_path, {"lane": 1}, name="lane_p1.json")) == []


def test_lane_eight_passes(arm, tmp_path):
    assert arm(_lane(tmp_path, {"lane": 8}, name="lane_p8.json")) == []


def test_two_matching_lanes_pass(arm, tmp_path):
    _lane(tmp_path, {"lane": 1}, name="lane_p1.json")
    _lane(tmp_path, {"lane": 2}, name="lane_p2.json")
    assert arm(tmp_path) == []


def test_a_mismatched_number_breaks(arm, tmp_path):
    bad = arm(_lane(tmp_path, {"lane": 5}, name="lane_p3.json"))
    assert len(bad) == 1 and "000001/lane_p3.json" in bad[0]


def test_the_message_names_both_numbers(arm, tmp_path):
    bad = arm(_lane(tmp_path, {"lane": 5}, name="lane_p3.json"))
    assert "lane 5" in bad[0] and "lane_p3" in bad[0]


def test_a_word_lane_is_skipped(arm, tmp_path):
    assert arm(_lane(tmp_path, {"lane": "Scheduling / batching"})) == []


def test_a_boolean_lane_is_skipped(arm, tmp_path):
    assert arm(_lane(tmp_path, {"lane": True})) == []


def test_a_missing_lane_is_skipped(arm, tmp_path):
    assert arm(_lane(tmp_path, {"id": "000001-p3"})) == []


def test_a_null_lane_is_skipped(arm, tmp_path):
    assert arm(_lane(tmp_path, {"lane": None})) == []


def test_an_odd_file_name_is_skipped(arm, tmp_path):
    assert arm(_lane(tmp_path, {"lane": 1}, name="lane_p1insitu.json")) == []


def test_a_plain_lane_file_is_ignored(arm, tmp_path):
    assert arm(_lane(tmp_path, {"lane": 1}, name="lane_l1.json")) == []


def test_a_document_that_is_not_an_object_is_skipped(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates/000001"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "lane_p3.json").write_text(json.dumps([3]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_missing_gates_directory_passes(arm, tmp_path):
    assert arm(tmp_path) == []


def test_two_mismatched_lanes_are_both_reported(arm, tmp_path):
    _lane(tmp_path, {"lane": 9}, name="lane_p1.json")
    _lane(tmp_path, {"lane": 9}, name="lane_p2.json")
    assert len(arm(tmp_path)) == 2


def test_a_negative_number_breaks(arm, tmp_path):
    assert len(arm(_lane(tmp_path, {"lane": -3}, name="lane_p3.json"))) == 1


def test_lane_ten_matches_a_two_digit_name(arm, tmp_path):
    assert arm(_lane(tmp_path, {"lane": 10}, name="lane_p10.json")) == []


def test_a_float_lane_is_skipped(arm, tmp_path):
    assert arm(_lane(tmp_path, {"lane": 3.0})) == []
