"""Arm 612: a placement probe counts the threads it moved since the last probe."""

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
    return checked._a_placement_probe_counts_the_threads_it_moved_unbound


def _record(tmp_path: Path, payload, run="000001", name="b1_step_placement_unpinned.json"):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    doc = payload if isinstance(payload, dict) else {"probes": payload}
    (gate / name).write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def _probe(index, cpus, moved):
    return {
        "i": index,
        "placement": {f"t{i}": cpu for i, cpu in enumerate(cpus)},
        "n_threads_moved_since_last": moved,
    }


def test_one_still_probe_passes(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(0, [3, 4], 0), _probe(1, [3, 4], 0)])) == []


def test_one_moved_thread_passes(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(0, [3, 4], 0), _probe(1, [3, 9], 1)])) == []


def test_both_threads_moving_passes(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(0, [3, 4], 0), _probe(1, [7, 9], 2)])) == []


def test_a_single_probe_is_not_judged(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(0, [3, 4], 5)])) == []


def test_the_first_probe_of_a_run_is_not_judged(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(0, [3, 4], 3), _probe(1, [3, 4], 0)])) == []


def test_a_count_of_zero_over_one_move_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, [_probe(0, [3, 4], 0), _probe(1, [3, 9], 0)]))
    assert len(bad) == 1
    assert "states 0 thread(s) moved" in bad[0]
    assert "but 1 of the 2 shared threads moved" in bad[0]


def test_a_count_above_the_moves_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, [_probe(0, [3, 4], 0), _probe(1, [3, 4], 2)]))
    assert len(bad) == 1
    assert "states 2 thread(s) moved" in bad[0]
    assert "but 0 of the 2 shared threads moved" in bad[0]


def test_one_break_per_pair(arm, tmp_path):
    payload = [_probe(0, [3, 4], 0), _probe(1, [5, 4], 0), _probe(2, [5, 6], 0)]
    bad = arm(_record(tmp_path, payload))
    assert len(bad) == 2


def test_a_missing_count_is_not_judged(arm, tmp_path):
    first = _probe(0, [3, 4], 0)
    second = {"i": 1, "placement": {"t0": 3, "t1": 9}}
    assert arm(_record(tmp_path, [first, second])) == []


def test_a_non_integer_count_is_not_judged(arm, tmp_path):
    first = _probe(0, [3, 4], 0)
    second = {"i": 1, "placement": {"t0": 3, "t1": 9}, "n_threads_moved_since_last": "1"}
    assert arm(_record(tmp_path, [first, second])) == []


def test_a_non_integer_index_is_not_judged(arm, tmp_path):
    first = _probe(0, [3, 4], 0)
    second = {"i": "1", "placement": {"t0": 3, "t1": 9}, "n_threads_moved_since_last": 5}
    assert arm(_record(tmp_path, [first, second])) == []


def test_a_hole_in_the_probe_numbers_is_not_judged(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(0, [3, 4], 0), _probe(3, [3, 9], 4)])) == []


def test_probes_out_of_order_are_sorted_first(arm, tmp_path):
    payload = [_probe(1, [3, 9], 1), _probe(0, [3, 4], 0)]
    assert arm(_record(tmp_path, payload)) == []


def test_a_pair_with_no_shared_thread_is_not_judged(arm, tmp_path):
    first = _probe(0, [3, 4], 0)
    second = {"i": 1, "placement": {"z0": 3, "z1": 9}, "n_threads_moved_since_last": 7}
    assert arm(_record(tmp_path, [first, second])) == []


def test_a_non_integer_cpu_is_not_judged(arm, tmp_path):
    first = _probe(0, [3, 4], 0)
    second = {"i": 1, "placement": {"t0": "cpu3", "t1": 9}, "n_threads_moved_since_last": 5}
    assert arm(_record(tmp_path, [first, second])) == []


def test_two_files_are_each_read(arm, tmp_path):
    first = [_probe(0, [3, 4], 0), _probe(1, [3, 9], 5)]
    second = [_probe(0, [3, 4], 0), _probe(1, [3, 9], 5)]
    _record(tmp_path, first, name="a.json")
    _record(tmp_path, second, name="b.json")
    assert len(arm(tmp_path)) == 2


def test_a_tree_with_no_gates_dir_passes(arm, tmp_path):
    assert arm(tmp_path) == []
