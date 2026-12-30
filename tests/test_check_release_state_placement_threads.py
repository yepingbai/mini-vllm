"""Arm 611: a placement probe counts the threads its placement shows."""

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
    return checked._a_placement_probe_counts_the_threads_it_placed_unbound


def _record(tmp_path: Path, payload, run="000001", name="b1_step_placement_unpinned.json"):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / name).write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def _probe(threads=2, seen=None):
    placement = {f"t{i}": 3 + i for i in range(threads)}
    return {"placement": placement, "threads_seen": threads if seen is None else seen}


def test_two_threads_pass(arm, tmp_path):
    assert arm(_record(tmp_path, _probe(2))) == []


def test_one_thread_passes(arm, tmp_path):
    assert arm(_record(tmp_path, _probe(1))) == []


def test_seventeen_threads_pass(arm, tmp_path):
    assert arm(_record(tmp_path, _probe(17))) == []


def test_a_count_above_the_entries_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, _probe(2, seen=3)))
    assert len(bad) == 1
    assert "threads_seen states 3 thread(s) beside 2 placed" in bad[0]


def test_a_count_below_the_entries_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, _probe(3, seen=2)))
    assert len(bad) == 1
    assert "states 2 thread(s) beside 3 placed" in bad[0]


def test_a_zero_beside_one_entry_breaks(arm, tmp_path):
    assert len(arm(_record(tmp_path, _probe(1, seen=0)))) == 1


def test_an_empty_placement_counts_zero(arm, tmp_path):
    assert arm(_record(tmp_path, {"placement": {}, "threads_seen": 0})) == []


def test_an_empty_placement_with_a_thread_breaks(arm, tmp_path):
    assert len(arm(_record(tmp_path, {"placement": {}, "threads_seen": 1}))) == 1


def test_a_probe_without_a_placement_is_not_judged(arm, tmp_path):
    assert arm(_record(tmp_path, {"threads_seen": 2})) == []


def test_a_probe_without_the_count_is_not_judged(arm, tmp_path):
    assert arm(_record(tmp_path, {"placement": {"t0": 3}})) == []


def test_a_count_that_is_not_a_number_is_not_judged(arm, tmp_path):
    assert arm(_record(tmp_path, {"placement": {"t0": 3}, "threads_seen": "1"})) == []


def test_a_boolean_count_is_not_judged(arm, tmp_path):
    assert arm(_record(tmp_path, {"placement": {"t0": 3}, "threads_seen": True})) == []


def test_a_placement_that_is_not_an_object_is_not_judged(arm, tmp_path):
    assert arm(_record(tmp_path, {"placement": [3, 4], "threads_seen": 2})) == []


def test_a_nested_probe_is_read(arm, tmp_path):
    payload = {"steps": [{"probe": _probe(2, seen=5)}]}
    bad = arm(_record(tmp_path, payload))
    assert len(bad) == 1
    assert "states 5 thread(s) beside 2 placed" in bad[0]


def test_a_nested_probe_that_agrees_passes(arm, tmp_path):
    assert arm(_record(tmp_path, {"steps": [{"probe": _probe(2)}]})) == []


def test_a_probe_beside_the_cpu_list_is_read(arm, tmp_path):
    payload = _probe(2, seen=2)
    payload["distinct_cpus"] = [3, 4]
    assert arm(_record(tmp_path, payload)) == []


def test_every_offending_record_is_named(arm, tmp_path):
    _record(tmp_path, {"a": _probe(2, seen=7)})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert bad[0].startswith("000001/b1_step_placement_unpinned.json:")


def test_a_tree_without_gates_passes(arm, tmp_path):
    assert arm(tmp_path) == []
