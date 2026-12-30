"""Arm 637: a placement run's two means average the probes on each side of its step."""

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
    return checked._a_placement_run_averages_the_probes_each_side_of_its_step_unbound


def _record(tmp_path: Path, payload, run="000001", name="b1_step_placement_unpinned.json"):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / name).write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def _run(values, index, pre, post):
    return {"values": values, "step": {"index": index, "pre_mean": pre, "post_mean": post}}


def test_means_of_the_probes_on_each_side_pass(arm, tmp_path):
    assert arm(_record(tmp_path, _run([10.0, 8.0, 9.0], 1, 9.0, 9.0))) == []


def test_a_single_probe_side_passes(arm, tmp_path):
    assert arm(_record(tmp_path, _run([10.0, 6.0], 0, 10.0, 6.0))) == []


def test_a_pre_mean_that_skips_a_probe_is_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, _run([10.0, 8.0, 9.0], 1, 10.0, 9.0)))
    assert len(bad) == 1
    assert "states pre_mean 10.0" in bad[0]


def test_a_post_mean_that_uses_the_wrong_side_is_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, _run([10.0, 8.0, 9.0], 1, 9.0, 8.5)))
    assert len(bad) == 1
    assert "states post_mean 8.5" in bad[0]


def test_both_means_wrong_are_reported_twice(arm, tmp_path):
    bad = arm(_record(tmp_path, _run([10.0, 8.0, 9.0], 1, 1.0, 2.0)))
    assert len(bad) == 2


def test_a_mean_off_more_than_the_last_file_digit_is_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, _run([10.0, 8.0], 0, 10.0, 8.0001)))
    assert len(bad) == 1


def test_a_mean_within_the_last_file_digit_passes(arm, tmp_path):
    assert arm(_record(tmp_path, _run([10.0, 8.0], 0, 10.0, 8.00004))) == []


def test_the_message_names_the_gate_directory(arm, tmp_path):
    bad = arm(_record(tmp_path, _run([10.0, 8.0], 0, 1.0, 8.0), run="082007"))
    assert len(bad) == 1
    assert bad[0].startswith("082007/b1_step_placement_unpinned.json: ")


def test_a_step_at_the_last_probe_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, _run([10.0, 8.0], 1, 10.0, 0.0))) == []


def test_a_negative_step_number_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, _run([10.0, 8.0], -1, 10.0, 8.0))) == []


def test_a_run_whose_values_are_not_a_list_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"values": 2, "step": {"index": 0, "pre_mean": 1.0, "post_mean": 1.0}})) == []


def test_a_run_with_one_value_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, _run([10.0], 0, 10.0, 10.0))) == []


def test_a_series_with_a_gap_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, _run([10.0, "8.0", 9.0], 1, 9.0, 9.0))) == []


def test_a_run_whose_step_is_not_a_mapping_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"values": [10.0, 8.0], "step": 1})) == []


def test_a_missing_or_boolean_mean_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"values": [10.0, 8.0], "step": {"index": 0, "pre_mean": None, "post_mean": True}})) == []


def test_a_top_level_list_payload_is_skipped(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates" / "000002"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "b1_step_placement_unpinned.json").write_text(json.dumps([[1, 2]]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_one_bad_run_among_good_ones_is_reported_once(arm, tmp_path):
    _record(tmp_path, _run([10.0, 9.0], 0, 10.0, 9.0), run="000003")
    _record(tmp_path, _run([10.0, 9.0], 0, 10.0, 9.0), run="000004")
    bad = arm(_record(tmp_path, _run([10.0, 9.0], 0, 1.0, 9.0), run="000005", name="c1_other.json"))
    assert len(bad) == 1
    assert bad[0].startswith("000005/c1_other.json: ")
