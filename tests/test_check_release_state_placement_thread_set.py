"""Arm 619: every probe of a placement run names the same set of threads."""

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
    return checked._a_placement_run_names_the_same_threads_unbound


def _record(tmp_path: Path, payload, run="000001", name="b1_step_placement_unpinned.json"):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    doc = payload if isinstance(payload, dict) else {"probes": payload}
    (gate / name).write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def _probe(index, threads):
    return {"i": index, "placement": {name: number for number, name in enumerate(threads)}}


def test_one_thread_set_throughout_passes(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(0, ["t0", "t1"]), _probe(1, ["t1", "t0"])])) == []


def test_a_single_probe_passes(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(0, ["t0"])])) == []


def test_a_swapped_thread_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, [_probe(0, ["t0", "t1"]), _probe(1, ["t0", "t2"])]))
    assert len(bad) == 1
    assert "dropped ['t1'], added ['t2']" in bad[0]


def test_a_break_names_the_probe(arm, tmp_path):
    bad = arm(_record(tmp_path, [_probe(0, ["t0"]), _probe(3, ["t9"])]))
    assert "probe 3 names 1 threads" in bad[0]


def test_a_break_names_the_file(arm, tmp_path):
    bad = arm(_record(tmp_path, [_probe(0, ["t0"]), _probe(1, ["t9"])]))
    assert "000001/b1_step_placement_unpinned.json" in bad[0]


def test_a_break_states_both_sizes(arm, tmp_path):
    bad = arm(_record(tmp_path, [_probe(0, ["t0", "t1"]), _probe(1, ["t0"])]))
    assert "the run's first probe names 2" in bad[0]


def test_one_break_per_offending_run(arm, tmp_path):
    payload = {"first": [_probe(0, ["a"]), _probe(1, ["b"])], "second": [_probe(0, ["c"]), _probe(1, ["d"])]}
    assert len(arm(_record(tmp_path, payload))) == 2


def test_a_steady_run_beside_a_changing_one(arm, tmp_path):
    payload = {"first": [_probe(0, ["a"]), _probe(1, ["a"])], "second": [_probe(0, ["c"]), _probe(1, ["d"])]}
    bad = arm(_record(tmp_path, payload))
    assert len(bad) == 1
    assert "/second" in bad[0]


def test_a_missing_gates_directory_passes(arm, tmp_path):
    assert arm(tmp_path) == []


def test_a_block_without_a_number_is_not_read(arm, tmp_path):
    assert arm(_record(tmp_path, [{"placement": {"t0": 1}}, {"placement": {"t1": 2}}])) == []


def test_a_block_without_a_placement_is_not_read(arm, tmp_path):
    assert arm(_record(tmp_path, [{"i": 0}, {"i": 1}])) == []


def test_a_list_placement_is_not_read(arm, tmp_path):
    payload = [_probe(0, ["t0"]), {"i": 1, "placement": ["t0", "t1"]}]
    assert arm(_record(tmp_path, payload)) == []


def test_a_text_placement_is_not_read(arm, tmp_path):
    payload = [_probe(0, ["t0"]), {"i": 1, "placement": "t0=0"}]
    assert arm(_record(tmp_path, payload)) == []


def test_a_second_file_is_judged_apart(arm, tmp_path):
    _record(tmp_path, [_probe(0, ["a"]), _probe(1, ["a"])], run="000001")
    bad = arm(_record(tmp_path, [_probe(0, ["a"]), _probe(1, ["b"])], run="000002", name="b2_step_placement_pinned.json"))
    assert len(bad) == 1
    assert "000002/b2_step_placement_pinned.json" in bad[0]


def test_two_changing_runs_in_two_files_are_both_reported(arm, tmp_path):
    _record(tmp_path, [_probe(0, ["a"]), _probe(1, ["b"])], run="000001")
    bad = arm(_record(tmp_path, [_probe(0, ["c"]), _probe(1, ["d"])], run="000002", name="b2_step_placement_pinned.json"))
    assert len(bad) == 2


def test_ignored_placements_do_not_hide_a_change(arm, tmp_path):
    payload = [_probe(0, ["a"]), {"i": 1, "placement": "x"}, _probe(2, ["b"])]
    assert len(arm(_record(tmp_path, payload))) == 1


def test_a_long_steady_run_passes(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(index, ["t0", "t1", "t2"]) for index in range(12)])) == []
