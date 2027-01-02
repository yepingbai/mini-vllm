"""Arm 634: a placement run points its step at the probe its stated fall starts at."""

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
    return checked._a_placement_run_points_its_step_at_the_probe_the_fall_starts_unbound


def _record(tmp_path: Path, payload, run="000001", name="b1_step_placement_unpinned.json"):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / name).write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def _run(index, values):
    return {"values": values, "step": {"index": index}}


def test_a_step_at_the_probe_the_fall_starts_from_passes(arm, tmp_path):
    assert arm(_record(tmp_path, _run(0, [10.0, 8.0, 9.0]))) == []


def test_a_step_before_a_late_fall_passes(arm, tmp_path):
    assert arm(_record(tmp_path, _run(1, [10.0, 9.0, 7.0]))) == []


def test_a_rising_series_points_at_its_gentlest_rise(arm, tmp_path):
    assert arm(_record(tmp_path, _run(0, [10.0, 12.0]))) == []


def test_a_step_one_probe_early_is_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, _run(1, [10.0, 8.0, 9.0])))
    assert len(bad) == 1
    assert "points its step at probe 1" in bad[0]
    assert "steepest fall starts at probe 0" in bad[0]


def test_a_step_one_probe_late_is_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, _run(2, [10.0, 8.0, 9.0])))
    assert len(bad) == 1
    assert "points its step at probe 2" in bad[0]


def test_a_step_past_the_series_is_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, _run(7, [10.0, 8.0])))
    assert len(bad) == 1
    assert "points its step at probe 7" in bad[0]


def test_a_negative_step_is_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, _run(-1, [10.0, 8.0])))
    assert len(bad) == 1
    assert "points its step at probe -1" in bad[0]


def test_the_message_names_the_probes_the_fall_spans(arm, tmp_path):
    bad = arm(_record(tmp_path, _run(0, [10.0, 12.0, 6.0])))
    assert len(bad) == 1
    assert "(probe 1 to 2)" in bad[0]


def test_the_message_names_the_gate_directory(arm, tmp_path):
    bad = arm(_record(tmp_path, _run(5, [10.0, 8.0]), run="082007"))
    assert len(bad) == 1
    assert bad[0].startswith("082007/b1_step_placement_unpinned.json: ")


def test_a_run_whose_values_is_not_a_list_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"values": 3, "step": {"index": 0}})) == []


def test_a_run_with_one_value_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, _run(0, [10.0]))) == []


def test_a_run_with_an_empty_series_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, _run(0, []))) == []


def test_a_series_with_a_gap_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, _run(0, [10.0, "8.0", 6.0]))) == []


def test_a_run_whose_step_is_not_a_mapping_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"values": [10.0, 8.0], "step": 1})) == []


def test_a_run_without_a_whole_probe_number_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"values": [10.0, 8.0], "step": {"index": None}})) == []
    assert arm(_record(tmp_path, {"values": [10.0, 8.0], "step": {"index": True}})) == []


def test_a_top_level_list_payload_is_skipped(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates" / "000002"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "b1_step_placement_unpinned.json").write_text(json.dumps([[1, 2]]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_one_bad_run_among_good_ones_is_reported_once(arm, tmp_path):
    _record(tmp_path, _run(0, [10.0, 8.0]), run="000003")
    _record(tmp_path, _run(0, [10.0, 12.0]), run="000004")
    bad = arm(_record(tmp_path, _run(1, [10.0, 8.0]), run="000005", name="c1_other.json"))
    assert len(bad) == 1
    assert bad[0].startswith("000005/c1_other.json: ")
