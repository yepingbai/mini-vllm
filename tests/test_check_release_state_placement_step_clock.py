"""Arm 636: a placement run clocks its step at the probe the split lands on."""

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
    return checked._a_placement_run_clocks_its_step_at_the_probe_it_lands_on_unbound


def _record(tmp_path: Path, payload, run="000001", name="b1_step_placement_unpinned.json"):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / name).write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def _run(index, at, times):
    return {
        "step": {"index": index, "at_t_s": at},
        "rows": [{"i": i, "t_s": t} for i, t in enumerate(times)],
    }


def test_a_clock_at_the_probe_the_step_lands_on_passes(arm, tmp_path):
    assert arm(_record(tmp_path, _run(1, 3.5, [1.0, 2.0, 3.5]))) == []


def test_a_clock_on_the_first_landing_passes(arm, tmp_path):
    assert arm(_record(tmp_path, _run(0, 1.5, [1.0, 1.5]))) == []


def test_a_clock_at_an_earlier_probe_is_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, _run(1, 2.0, [1.0, 2.0, 3.5])))
    assert len(bad) == 1
    assert "clocks its step at 2.0s" in bad[0]
    assert "probe 2) was read at 3.5s" in bad[0]


def test_a_clock_between_two_probes_is_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, _run(1, 2.75, [1.0, 2.0, 3.5])))
    assert len(bad) == 1
    assert "clocks its step at 2.75s" in bad[0]


def test_a_clock_off_by_more_than_the_tolerance_is_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, _run(1, 2.0011, [1.0, 2.0, 2.0])))
    assert len(bad) == 1


def test_a_clock_within_a_millisecond_passes(arm, tmp_path):
    assert arm(_record(tmp_path, _run(1, 2.0004, [1.0, 2.0, 2.0]))) == []


def test_the_message_names_the_gate_directory(arm, tmp_path):
    bad = arm(_record(tmp_path, _run(0, 9.0, [1.0, 2.0]), run="083004"))
    assert len(bad) == 1
    assert bad[0].startswith("083004/b1_step_placement_unpinned.json: ")


def test_a_step_landing_past_the_rows_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, _run(5, 0.5, [1.0, 2.0]))) == []


def test_a_negative_step_number_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, _run(-3, 0.5, [1.0, 2.0]))) == []


def test_a_run_whose_rows_are_not_a_list_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"step": {"index": 0, "at_t_s": 1.0}, "rows": 2})) == []


def test_a_run_with_no_rows_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"step": {"index": 0, "at_t_s": 1.0}, "rows": []})) == []


def test_a_run_whose_step_is_not_a_mapping_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"step": 2.0, "rows": [{"i": 0, "t_s": 1.0}]})) == []


def test_a_step_without_a_whole_probe_number_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"step": {"index": True, "at_t_s": 1.0}, "rows": [{"i": 0, "t_s": 1.0}]})) == []


def test_a_step_without_a_numeric_clock_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"step": {"index": 0, "at_t_s": None}, "rows": [{"i": 0, "t_s": 1.0}]})) == []


def test_a_landing_row_without_a_numeric_time_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"step": {"index": 0, "at_t_s": 1.0}, "rows": [{"i": 0, "t_s": 0.5}, {"i": 1, "t_s": "1.0"}]})) == []


def test_a_top_level_list_payload_is_skipped(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates" / "000002"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "b1_step_placement_unpinned.json").write_text(json.dumps([[1, 2]]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_one_bad_run_among_good_ones_is_reported_once(arm, tmp_path):
    _record(tmp_path, _run(0, 1.5, [1.0, 1.5]), run="000003")
    _record(tmp_path, _run(1, 3.0, [1.0, 2.0, 3.0]), run="000004")
    bad = arm(_record(tmp_path, _run(0, 9.0, [1.0, 1.5]), run="000005", name="c1_other.json"))
    assert len(bad) == 1
    assert bad[0].startswith("000005/c1_other.json: ")
