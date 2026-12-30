"""Arm 618: a placement probe names its distinct cpus once each, in order."""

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
    return checked._a_placement_probe_names_its_cpus_once_in_order_unbound


def _record(tmp_path: Path, payload, run="000001", name="b1_step_placement_unpinned.json"):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    doc = payload if isinstance(payload, dict) else {"probes": payload}
    (gate / name).write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def _probe(index, cpus):
    return {"i": index, "distinct_cpus": cpus, "placement": {"t0": 3}}


def test_an_ordered_list_passes(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(0, [0, 3, 7])])) == []


def test_an_empty_list_passes(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(0, [])])) == []


def test_a_single_cpu_passes(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(0, [5])])) == []


def test_a_repeated_cpu_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, [_probe(0, [0, 3, 3])]))
    assert len(bad) == 1
    assert "[0, 3, 3], not each once in order" in bad[0]


def test_an_unordered_pair_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, [_probe(0, [7, 3])]))
    assert len(bad) == 1


def test_a_break_names_the_probe(arm, tmp_path):
    bad = arm(_record(tmp_path, [_probe(4, [7, 3])]))
    assert "probe 4" in bad[0]


def test_a_break_names_the_file(arm, tmp_path):
    bad = arm(_record(tmp_path, [_probe(0, [2, 1])]))
    assert "000001/b1_step_placement_unpinned.json" in bad[0]


def test_one_break_per_offending_probe(arm, tmp_path):
    payload = [_probe(0, [3, 1]), _probe(1, [0, 2]), _probe(2, [4, 2])]
    assert len(arm(_record(tmp_path, payload))) == 2


def test_a_missing_gates_directory_passes(arm, tmp_path):
    assert arm(tmp_path) == []


def test_a_block_without_a_placement_is_not_read(arm, tmp_path):
    assert arm(_record(tmp_path, [{"i": 0, "distinct_cpus": [3, 1]}])) == []


def test_a_block_without_a_cpu_list_is_not_read(arm, tmp_path):
    assert arm(_record(tmp_path, [{"i": 0, "placement": {"t0": 3}}])) == []


def test_a_text_cpu_is_not_read(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(0, [3, "1"])])) == []


def test_a_boolean_cpu_is_not_read(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(0, [3, True])])) == []


def test_a_float_cpu_is_not_read(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(0, [3, 1.0])])) == []


def test_a_cpu_list_that_is_not_a_list_is_not_read(arm, tmp_path):
    assert arm(_record(tmp_path, [{"i": 0, "distinct_cpus": "0,3", "placement": {"t0": 3}}])) == []


def test_a_second_file_is_judged_apart(arm, tmp_path):
    _record(tmp_path, [_probe(0, [0, 1])], run="000001")
    bad = arm(_record(tmp_path, [_probe(0, [1, 0])], run="000002", name="b2_step_placement_pinned.json"))
    assert len(bad) == 1
    assert "000002/b2_step_placement_pinned.json" in bad[0]


def test_a_long_ordered_run_passes(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(index, list(range(index, index + 5))) for index in range(8)])) == []
