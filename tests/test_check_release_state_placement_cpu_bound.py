"""Arm 620: a placement probe names no more distinct cpus than it has threads."""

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
    return checked._a_placement_probe_has_no_more_cpus_than_threads_unbound


def _record(tmp_path: Path, payload, run="000001", name="b1_step_placement_unpinned.json"):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    doc = payload if isinstance(payload, dict) else {"probes": payload}
    (gate / name).write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def _probe(index, threads, cpus):
    return {"i": index, "placement": {name: number for number, name in enumerate(threads)}, "distinct_cpus": cpus}


def test_fewer_cpus_than_threads_passes(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(0, ["t0", "t1", "t2"], [0, 1])])) == []


def test_one_cpu_per_thread_passes(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(0, ["t0", "t1"], [0, 1])])) == []


def test_more_cpus_than_threads_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, [_probe(0, ["t0", "t1"], [0, 1, 2])]))
    assert len(bad) == 1
    assert "3 distinct cpus for 2 threads" in bad[0]


def test_a_break_names_the_probe(arm, tmp_path):
    bad = arm(_record(tmp_path, [_probe(7, ["t0"], [0, 1])]))
    assert "probe 7" in bad[0]


def test_a_break_names_the_file(arm, tmp_path):
    bad = arm(_record(tmp_path, [_probe(0, ["t0"], [0, 1])]))
    assert "000001/b1_step_placement_unpinned.json" in bad[0]


def test_one_break_per_offending_probe(arm, tmp_path):
    payload = [_probe(0, ["t0"], [0, 1]), _probe(1, ["t0", "t1"], [0]), _probe(2, ["t1"], [3, 4])]
    assert len(arm(_record(tmp_path, payload))) == 2


def test_a_missing_gates_directory_passes(arm, tmp_path):
    assert arm(tmp_path) == []


def test_a_block_without_a_placement_is_not_read(arm, tmp_path):
    assert arm(_record(tmp_path, [{"i": 0, "distinct_cpus": [0, 1, 2]}])) == []


def test_a_block_without_a_cpu_list_is_not_read(arm, tmp_path):
    assert arm(_record(tmp_path, [{"i": 0, "placement": {"t0": 0}}])) == []


def test_a_list_placement_is_not_read(arm, tmp_path):
    assert arm(_record(tmp_path, [{"i": 0, "placement": ["t0"], "distinct_cpus": [0, 1]}])) == []


def test_a_text_cpu_list_is_not_read(arm, tmp_path):
    assert arm(_record(tmp_path, [{"i": 0, "placement": {"t0": 0}, "distinct_cpus": "0,1"}])) == []


def test_an_empty_placement_with_no_cpus_passes(arm, tmp_path):
    assert arm(_record(tmp_path, [{"i": 0, "placement": {}, "distinct_cpus": []}])) == []


def test_an_empty_placement_with_cpus_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, [{"i": 0, "placement": {}, "distinct_cpus": [0]}]))
    assert len(bad) == 1


def test_a_second_file_is_judged_apart(arm, tmp_path):
    _record(tmp_path, [_probe(0, ["t0"], [0])], run="000001")
    bad = arm(_record(tmp_path, [_probe(0, ["t0"], [0, 1])], run="000002", name="b2_step_placement_pinned.json"))
    assert len(bad) == 1
    assert "000002/b2_step_placement_pinned.json" in bad[0]


def test_two_offending_probes_in_two_files_are_both_reported(arm, tmp_path):
    _record(tmp_path, [_probe(0, ["t0"], [0, 1])], run="000001")
    bad = arm(_record(tmp_path, [_probe(0, ["t0"], [2, 3])], run="000002", name="b2_step_placement_pinned.json"))
    assert len(bad) == 2


def test_a_long_run_within_its_thread_count_passes(arm, tmp_path):
    payload = [_probe(index, [f"t{n}" for n in range(22)], list(range(10))) for index in range(8)]
    assert arm(_record(tmp_path, payload)) == []


def test_ignored_blocks_do_not_hide_a_break(arm, tmp_path):
    payload = [_probe(0, ["t0"], [0]), {"i": 1, "placement": {"t0": 0}}, _probe(2, ["t0"], [0, 1])]
    assert len(arm(_record(tmp_path, payload))) == 1
