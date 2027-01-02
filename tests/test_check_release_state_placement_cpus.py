"""Arm 610: a placement probe lists the cpus its placement shows."""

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
    return checked._a_placement_probe_lists_the_cpus_it_placed_unbound


def _record(tmp_path: Path, payload, run="000001", name="b1_step_placement_unpinned.json"):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / name).write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def _probe(cpus=(3, 4)):
    placement = {f"t{i}": cpu for i, cpu in enumerate(cpus)}
    return {"placement": placement, "distinct_cpus": sorted(set(cpus)), "threads_seen": len(cpus)}


def test_two_cpus_pass(arm, tmp_path):
    assert arm(_record(tmp_path, _probe((3, 4)))) == []


def test_one_cpu_twice_passes(arm, tmp_path):
    assert arm(_record(tmp_path, _probe((5, 5)))) == []


def test_seventeen_cpus_pass(arm, tmp_path):
    assert arm(_record(tmp_path, _probe(tuple(range(17))))) == []


def test_a_cpu_missing_from_the_list_breaks(arm, tmp_path):
    payload = _probe((3, 4))
    payload["distinct_cpus"] = [3]
    bad = arm(_record(tmp_path, payload))
    assert len(bad) == 1
    assert "distinct_cpus lists 1 cpu(s) beside 2 in the placement" in bad[0]


def test_a_cpu_the_placement_never_shows_breaks(arm, tmp_path):
    payload = _probe((3, 4))
    payload["distinct_cpus"] = [3, 4, 9]
    bad = arm(_record(tmp_path, payload))
    assert len(bad) == 1
    assert "lists 3 cpu(s) beside 2" in bad[0]


def test_an_unsorted_list_breaks(arm, tmp_path):
    payload = _probe((3, 4))
    payload["distinct_cpus"] = [4, 3]
    bad = arm(_record(tmp_path, payload))
    assert len(bad) == 1
    assert "lists 2 cpu(s) beside 2 in the placement" in bad[0]


def test_a_duplicate_in_the_list_breaks(arm, tmp_path):
    payload = _probe((3, 4))
    payload["distinct_cpus"] = [3, 3, 4]
    assert len(arm(_record(tmp_path, payload))) == 1


def test_an_empty_placement_and_empty_list_pass(arm, tmp_path):
    assert arm(_record(tmp_path, {"placement": {}, "distinct_cpus": []})) == []


def test_an_empty_placement_with_a_cpu_breaks(arm, tmp_path):
    assert len(arm(_record(tmp_path, {"placement": {}, "distinct_cpus": [3]}))) == 1


def test_a_probe_without_a_placement_is_not_judged(arm, tmp_path):
    assert arm(_record(tmp_path, {"distinct_cpus": [3, 4]})) == []


def test_a_probe_without_the_list_is_not_judged(arm, tmp_path):
    assert arm(_record(tmp_path, {"placement": {"t0": 3}})) == []


def test_a_list_that_is_not_a_list_is_not_judged(arm, tmp_path):
    assert arm(_record(tmp_path, {"placement": {"t0": 3}, "distinct_cpus": "3"})) == []


def test_a_placement_with_a_name_for_a_cpu_is_not_judged(arm, tmp_path):
    assert arm(_record(tmp_path, {"placement": {"t0": "3"}, "distinct_cpus": [3]})) == []


def test_a_boolean_cpu_is_not_judged(arm, tmp_path):
    assert arm(_record(tmp_path, {"placement": {"t0": True}, "distinct_cpus": [1]})) == []


def test_a_nested_probe_is_read(arm, tmp_path):
    payload = {"steps": [{"probe": _probe((3, 4))}]}
    payload["steps"][0]["probe"]["distinct_cpus"] = [3]
    bad = arm(_record(tmp_path, payload))
    assert len(bad) == 1
    assert "/steps/0/probe" in bad[0]


def test_a_nested_probe_that_agrees_passes(arm, tmp_path):
    assert arm(_record(tmp_path, {"steps": [{"probe": _probe((3, 4))}]})) == []


def test_every_offending_record_is_named(arm, tmp_path):
    _record(tmp_path, {"a": {"placement": {"t0": 3}, "distinct_cpus": [4]}})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert bad[0].startswith("000001/b1_step_placement_unpinned.json/a:")


def test_a_tree_without_gates_passes(arm, tmp_path):
    assert arm(tmp_path) == []
