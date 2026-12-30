"""Arm 616: a placement probe moves no more threads than it says it saw."""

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
    return checked._a_placement_probe_moves_no_more_threads_than_it_saw_unbound


def _record(tmp_path: Path, payload, run="000001", name="b1_step_placement_unpinned.json"):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    doc = payload if isinstance(payload, dict) else {"probes": payload}
    (gate / name).write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def _probe(index, seen, moved):
    return {"i": index, "threads_seen": seen, "n_threads_moved_since_last": moved, "placement": {"t0": 3}}


def test_moving_fewer_than_seen_passes(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(0, 32, 4)])) == []


def test_moving_exactly_what_was_seen_passes(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(0, 32, 32)])) == []


def test_moving_nobody_passes(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(0, 32, 0)])) == []


def test_moving_more_than_seen_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, [_probe(0, 8, 9)]))
    assert len(bad) == 1
    assert "moved 9 threads but says it saw 8" in bad[0]


def test_a_break_names_the_probe(arm, tmp_path):
    bad = arm(_record(tmp_path, [_probe(3, 8, 12)]))
    assert "probe 3" in bad[0]


def test_a_break_names_the_file(arm, tmp_path):
    bad = arm(_record(tmp_path, [_probe(0, 1, 2)]))
    assert "000001/b1_step_placement_unpinned.json" in bad[0]


def test_one_break_per_offending_probe(arm, tmp_path):
    payload = [_probe(0, 8, 9), _probe(1, 8, 10), _probe(2, 8, 3)]
    assert len(arm(_record(tmp_path, payload))) == 2


def test_a_missing_gates_directory_passes(arm, tmp_path):
    assert arm(tmp_path) == []


def test_a_block_without_a_placement_is_not_read(arm, tmp_path):
    assert arm(_record(tmp_path, [{"threads_seen": 8, "n_threads_moved_since_last": 9}])) == []


def test_a_block_without_a_moved_count_is_not_read(arm, tmp_path):
    assert arm(_record(tmp_path, [{"threads_seen": 8, "placement": {"t0": 3}}])) == []


def test_a_text_moved_count_is_not_read(arm, tmp_path):
    payload = [{"threads_seen": 8, "n_threads_moved_since_last": "9", "placement": {"t0": 3}}]
    assert arm(_record(tmp_path, payload)) == []


def test_a_boolean_moved_count_is_not_read(arm, tmp_path):
    payload = [{"threads_seen": 0, "n_threads_moved_since_last": True, "placement": {"t0": 3}}]
    assert arm(_record(tmp_path, payload)) == []


def test_a_float_moved_count_is_not_read(arm, tmp_path):
    payload = [{"threads_seen": 8, "n_threads_moved_since_last": 9.0, "placement": {"t0": 3}}]
    assert arm(_record(tmp_path, payload)) == []


def test_a_text_thread_count_is_not_read(arm, tmp_path):
    payload = [{"threads_seen": "8", "n_threads_moved_since_last": 9, "placement": {"t0": 3}}]
    assert arm(_record(tmp_path, payload)) == []


def test_a_second_file_is_judged_apart(arm, tmp_path):
    _record(tmp_path, [_probe(0, 32, 4)], run="000001")
    bad = arm(_record(tmp_path, [_probe(0, 4, 5)], run="000002", name="b2_step_placement_pinned.json"))
    assert len(bad) == 1
    assert "000002/b2_step_placement_pinned.json" in bad[0]


def test_two_offending_probes_in_two_files_are_both_reported(arm, tmp_path):
    _record(tmp_path, [_probe(0, 2, 3)], run="000001")
    bad = arm(_record(tmp_path, [_probe(0, 2, 4)], run="000002", name="b2_step_placement_pinned.json"))
    assert len(bad) == 2


def test_a_whole_run_within_its_thread_count_passes(arm, tmp_path):
    payload = [_probe(index, 32, index) for index in range(6)]
    assert arm(_record(tmp_path, payload)) == []
