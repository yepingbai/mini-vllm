"""Arm 617: every probe of a placement run reads the same number of threads."""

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
    return checked._a_placement_run_keeps_one_thread_count_unbound


def _record(tmp_path: Path, payload, run="000001", name="b1_step_placement_unpinned.json"):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    doc = payload if isinstance(payload, dict) else {"probes": payload}
    (gate / name).write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def _probe(index, seen):
    return {"i": index, "threads_seen": seen, "placement": {"t0": 3}}


def test_one_count_throughout_passes(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(0, 22), _probe(1, 22)])) == []


def test_a_single_probe_passes(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(0, 22)])) == []


def test_a_changed_count_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, [_probe(0, 22), _probe(1, 16)]))
    assert len(bad) == 1
    assert "[22, 16]" in bad[0]


def test_a_break_names_the_run(arm, tmp_path):
    bad = arm(_record(tmp_path, [_probe(0, 8), _probe(1, 4)]))
    assert "instead of one count throughout" in bad[0]


def test_a_break_names_the_file(arm, tmp_path):
    bad = arm(_record(tmp_path, [_probe(0, 8), _probe(1, 4)]))
    assert "000001/b1_step_placement_unpinned.json" in bad[0]


def test_one_break_per_offending_run(arm, tmp_path):
    payload = {"first": [_probe(0, 8), _probe(1, 4)], "second": [_probe(0, 2), _probe(1, 3)]}
    assert len(arm(_record(tmp_path, payload))) == 2


def test_a_steady_run_beside_a_changing_one(arm, tmp_path):
    payload = {"first": [_probe(0, 8), _probe(1, 8)], "second": [_probe(0, 2), _probe(1, 3)]}
    bad = arm(_record(tmp_path, payload))
    assert len(bad) == 1
    assert "/second" in bad[0]


def test_a_missing_gates_directory_passes(arm, tmp_path):
    assert arm(tmp_path) == []


def test_a_block_without_a_placement_is_not_read(arm, tmp_path):
    assert arm(_record(tmp_path, [{"threads_seen": 8}, {"threads_seen": 4}])) == []


def test_a_block_without_a_count_is_not_read(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(0, 8), _probe(1, 8), {"i": 2, "placement": {"t0": 3}}])) == []


def test_a_text_count_is_not_read(arm, tmp_path):
    payload = [_probe(0, 8), {"i": 1, "threads_seen": "4", "placement": {"t0": 3}}]
    assert arm(_record(tmp_path, payload)) == []


def test_a_boolean_count_is_not_read(arm, tmp_path):
    payload = [_probe(0, 8), {"i": 1, "threads_seen": True, "placement": {"t0": 3}}]
    assert arm(_record(tmp_path, payload)) == []


def test_a_float_count_is_not_read(arm, tmp_path):
    payload = [_probe(0, 8), {"i": 1, "threads_seen": 4.0, "placement": {"t0": 3}}]
    assert arm(_record(tmp_path, payload)) == []


def test_a_second_file_is_judged_apart(arm, tmp_path):
    _record(tmp_path, [_probe(0, 22), _probe(1, 22)], run="000001")
    bad = arm(_record(tmp_path, [_probe(0, 22), _probe(1, 12)], run="000002", name="b2_step_placement_pinned.json"))
    assert len(bad) == 1
    assert "000002/b2_step_placement_pinned.json" in bad[0]


def test_two_changing_runs_in_two_files_are_both_reported(arm, tmp_path):
    _record(tmp_path, [_probe(0, 2), _probe(1, 3)], run="000001")
    bad = arm(_record(tmp_path, [_probe(0, 4), _probe(1, 5)], run="000002", name="b2_step_placement_pinned.json"))
    assert len(bad) == 2


def test_an_ignored_count_does_not_hide_a_change(arm, tmp_path):
    payload = [_probe(0, 8), {"i": 1, "threads_seen": "x", "placement": {"t0": 3}}, _probe(2, 4)]
    assert len(arm(_record(tmp_path, payload))) == 1


def test_a_long_steady_run_passes(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(index, 22) for index in range(20)])) == []
