"""Arm 633: a placement run states the largest slip its own series measured."""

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
    return checked._a_placement_run_states_the_largest_slip_it_measured_unbound


def _record(tmp_path: Path, payload, run="000001", name="b1_step_placement_unpinned.json"):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / name).write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def _run(values, largest):
    return {"values": values, "step": {"largest_pct": largest}}


def test_a_stated_slip_the_series_shows_passes(arm, tmp_path):
    assert arm(_record(tmp_path, _run([10.0, 8.0, 9.0], -20.0))) == []


def test_a_stated_slip_rounded_to_the_hundredth_passes(arm, tmp_path):
    assert arm(_record(tmp_path, _run([100.0, 85.064], -14.94))) == []


def test_a_stated_slip_within_half_a_hundredth_passes(arm, tmp_path):
    assert arm(_record(tmp_path, _run([100.0, 85.0639], -14.94))) == []


def test_a_series_that_only_rises_states_its_smallest_rise(arm, tmp_path):
    assert arm(_record(tmp_path, _run([10.0, 12.0], 20.0))) == []


def test_a_slip_larger_than_the_series_shows_is_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, _run([10.0, 8.0, 9.0], -25.0)))
    assert len(bad) == 1
    assert "states a largest slip of -25.0%" in bad[0]
    assert "steepest fall is -20.0%" in bad[0]


def test_a_slip_smaller_than_the_series_shows_is_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, _run([10.0, 8.0, 9.0], -19.99)))
    assert len(bad) == 1
    assert "steepest fall is -20.0%" in bad[0]


def test_a_sign_flipped_slip_is_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, _run([10.0, 8.0, 9.0], 20.0)))
    assert len(bad) == 1
    assert "states a largest slip of 20.0%" in bad[0]


def test_the_message_names_the_probes_the_fall_spans(arm, tmp_path):
    bad = arm(_record(tmp_path, _run([10.0, 12.0, 6.0], -40.0)))
    assert len(bad) == 1
    assert "(probe 1 to 2)" in bad[0]


def test_the_message_names_the_gate_directory(arm, tmp_path):
    bad = arm(_record(tmp_path, _run([10.0, 8.0], -1.0), run="082007"))
    assert len(bad) == 1
    assert bad[0].startswith("082007/b1_step_placement_unpinned.json: ")


def test_a_run_whose_values_is_not_a_list_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"values": 20, "step": {"largest_pct": -1.0}})) == []


def test_a_run_with_one_value_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, _run([10.0], -1.0))) == []


def test_a_run_with_an_empty_series_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, _run([], -1.0))) == []


def test_a_series_with_a_gap_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, _run([10.0, "8.0", 6.0], -30.0))) == []


def test_a_run_whose_step_is_not_a_mapping_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"values": [10.0, 8.0], "step": -20.0})) == []


def test_a_run_without_a_numeric_slip_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"values": [10.0, 8.0], "step": {"largest_pct": None}})) == []
    assert arm(_record(tmp_path, {"values": [10.0, 8.0], "step": {"largest_pct": True}})) == []


def test_a_top_level_list_payload_is_skipped(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates" / "000002"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "b1_step_placement_unpinned.json").write_text(json.dumps([[1, 2]]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_one_bad_run_among_good_ones_is_reported_once(arm, tmp_path):
    _record(tmp_path, _run([10.0, 8.0], -20.0), run="000003")
    _record(tmp_path, _run([10.0, 12.0], 20.0), run="000004")
    bad = arm(_record(tmp_path, _run([10.0, 8.0], -3.0), run="000005", name="c1_other.json"))
    assert len(bad) == 1
    assert bad[0].startswith("000005/c1_other.json: ")
