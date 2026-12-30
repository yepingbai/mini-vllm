"""Arm 628: a placement probe reports the number of threads its placement actually moved."""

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
    return checked._a_placement_run_counts_the_threads_its_placement_moved_unbound


def _record(tmp_path: Path, payload, run="000001", name="b1_step_placement_unpinned.json"):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / name).write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def _row(index, placement, moved):
    return {"i": index, "placement": placement, "n_threads_moved_since_last": moved}


def _run(rows):
    return {"rows": rows}


def test_a_probe_that_reports_its_one_move_passes(arm, tmp_path):
    rows = [_row(0, {"t0": 1, "t1": 2}, 0), _row(1, {"t0": 3, "t1": 2}, 1)]
    assert arm(_record(tmp_path, _run(rows))) == []


def test_a_probe_that_reports_no_move_passes(arm, tmp_path):
    rows = [_row(0, {"t0": 1}, 0), _row(1, {"t0": 1}, 0)]
    assert arm(_record(tmp_path, _run(rows))) == []


def test_a_probe_reporting_fewer_moves_than_it_made_is_reported(arm, tmp_path):
    rows = [_row(0, {"t0": 1, "t1": 2}, 0), _row(1, {"t0": 3, "t1": 4}, 1)]
    bad = arm(_record(tmp_path, _run(rows)))
    assert len(bad) == 1
    assert "reports 1 threads moved but its placement moves 2" in bad[0]


def test_a_probe_reporting_more_moves_than_it_made_is_reported(arm, tmp_path):
    rows = [_row(0, {"t0": 1}, 0), _row(1, {"t0": 1}, 3)]
    bad = arm(_record(tmp_path, _run(rows)))
    assert len(bad) == 1
    assert "reports 3 threads moved but its placement moves 0" in bad[0]


def test_a_thread_that_leaves_the_map_counts_as_moved(arm, tmp_path):
    rows = [_row(0, {"t0": 1, "t1": 2}, 0), _row(1, {"t0": 1}, 1)]
    assert arm(_record(tmp_path, _run(rows))) == []


def test_a_thread_that_appears_in_the_map_counts_as_moved(arm, tmp_path):
    rows = [_row(0, {"t0": 1}, 0), _row(1, {"t0": 1, "t1": 9}, 1)]
    assert arm(_record(tmp_path, _run(rows))) == []


def test_a_probe_swapping_two_threads_reports_two(arm, tmp_path):
    rows = [_row(0, {"t0": 1, "t1": 2}, 0), _row(1, {"t0": 2, "t1": 1}, 2)]
    assert arm(_record(tmp_path, _run(rows))) == []


def test_the_first_probe_is_not_judged(arm, tmp_path):
    rows = [_row(0, {"t0": 1}, 7), _row(1, {"t0": 1}, 0)]
    assert arm(_record(tmp_path, _run(rows))) == []


def test_two_offending_probes_are_both_reported(arm, tmp_path):
    rows = [
        _row(0, {"t0": 1}, 0),
        _row(1, {"t0": 2}, 5),
        _row(2, {"t0": 3}, 9),
    ]
    assert len(arm(_record(tmp_path, _run(rows)))) == 2


def test_two_offending_runs_are_both_reported(arm, tmp_path):
    rows = [_row(0, {"t0": 1}, 0), _row(1, {"t0": 1}, 4)]
    root = _record(tmp_path, _run(rows), run="000001")
    _record(root, _run(rows), run="000002")
    assert len(arm(root)) == 2


def test_a_probe_without_a_movement_count_is_skipped(arm, tmp_path):
    rows = [{"i": 0, "placement": {"t0": 1}}, {"i": 1, "placement": {"t0": 2}}]
    assert arm(_record(tmp_path, _run(rows))) == []


def test_a_movement_count_that_is_not_a_number_is_skipped(arm, tmp_path):
    rows = [_row(0, {"t0": 1}, 0), _row(1, {"t0": 1}, "0")]
    assert arm(_record(tmp_path, _run(rows))) == []


def test_a_probe_without_a_placement_breaks_the_chain(arm, tmp_path):
    rows = [{"i": 0, "placement": {"t0": 1}, "n_threads_moved_since_last": 0},
            {"i": 1},
            _row(2, {"t0": 3}, 3)]
    assert arm(_record(tmp_path, _run(rows))) == []


def test_a_probe_placing_on_a_non_integer_cpu_is_skipped(arm, tmp_path):
    rows = [_row(0, {"t0": 1}, 0), _row(1, {"t0": "2"}, 4)]
    assert arm(_record(tmp_path, _run(rows))) == []


def test_a_run_whose_rows_is_not_a_list_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"rows": 3})) == []


def test_a_tree_without_gates_passes(arm, tmp_path):
    assert arm(tmp_path) == []


def test_a_top_level_list_payload_is_skipped(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates" / "000001"
    gate.mkdir(parents=True, exist_ok=True)
    rows = [_row(0, {"t0": 1}, 0), _row(1, {"t0": 2}, 1)]
    (gate / "b1_step_placement_unpinned.json").write_text(json.dumps(rows), encoding="utf-8")
    assert arm(tmp_path) == []
