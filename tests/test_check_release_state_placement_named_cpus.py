"""Arm 627: a placement probe names as its distinct cpus exactly the cpus it placed on."""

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
    return checked._a_placement_run_names_the_cpus_its_placement_reads_unbound


def _record(tmp_path: Path, payload, run="000001", name="b1_step_placement_unpinned.json"):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / name).write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def _row(index=0, placement=None, listed=None):
    return {
        "i": index,
        "placement": {"t0": 1, "t1": 2} if placement is None else placement,
        "distinct_cpus": [1, 2] if listed is None else listed,
    }


def _run(rows):
    return {"rows": rows}


def test_a_probe_whose_cpus_match_its_placement_passes(arm, tmp_path):
    assert arm(_record(tmp_path, _run([_row()]))) == []


def test_a_probe_with_one_cpu_on_many_threads_passes(arm, tmp_path):
    row = _row(placement={"t0": 5, "t1": 5, "t2": 5}, listed=[5])
    assert arm(_record(tmp_path, _run([row]))) == []


def test_a_probe_that_omits_a_cpu_it_placed_on_is_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, _run([_row(placement={"t0": 1, "t1": 2}, listed=[1])])))
    assert len(bad) == 1
    assert "places its threads on 2 cpus but files 1 distinct cpus" in bad[0]


def test_a_probe_that_names_a_cpu_it_never_placed_on_is_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, _run([_row(placement={"t0": 1, "t1": 2}, listed=[1, 2, 3])])))
    assert len(bad) == 1
    assert "places its threads on 2 cpus but files 3 distinct cpus" in bad[0]


def test_a_probe_listing_its_cpus_out_of_order_passes(arm, tmp_path):
    row = _row(placement={"t0": 2, "t1": 1}, listed=[2, 1])
    assert arm(_record(tmp_path, _run([row]))) == []


def test_a_probe_listing_a_cpu_twice_passes(arm, tmp_path):
    row = _row(placement={"t0": 1, "t1": 2}, listed=[1, 2, 2])
    assert arm(_record(tmp_path, _run([row]))) == []


def test_two_offending_probes_are_both_reported(arm, tmp_path):
    rows = [
        _row(0, placement={"t0": 1, "t1": 2}, listed=[1]),
        _row(1, placement={"t0": 3}, listed=[3, 4]),
    ]
    assert len(arm(_record(tmp_path, _run(rows)))) == 2


def test_two_offending_runs_are_both_reported(arm, tmp_path):
    root = _record(tmp_path, _run([_row(listed=[1])]), run="000001")
    _record(root, _run([_row(listed=[1])]), run="000002")
    assert len(arm(root)) == 2


def test_a_probe_without_a_placement_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, _run([{"i": 0, "distinct_cpus": [1]}]))) == []


def test_a_probe_with_an_empty_placement_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, _run([_row(placement={}, listed=[])]))) == []


def test_a_probe_whose_placement_is_not_a_map_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, _run([_row(placement=[1, 2])]))) == []


def test_a_probe_without_distinct_cpus_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, _run([{"i": 0, "placement": {"t0": 1}}]))) == []


def test_a_probe_whose_distinct_cpus_is_not_a_list_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, _run([_row(listed=1)]))) == []


def test_a_probe_with_a_non_integer_cpu_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, _run([_row(listed=["1", "2"])]))) == []


def test_a_probe_placing_on_a_non_integer_cpu_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, _run([_row(placement={"t0": "1"})]))) == []


def test_a_run_whose_rows_is_not_a_list_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"rows": 2})) == []


def test_a_tree_without_gates_passes(arm, tmp_path):
    assert arm(tmp_path) == []
