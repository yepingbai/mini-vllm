"""Arm 615: a thread-placement run numbers its probes from zero without a gap."""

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
    return checked._a_placement_probe_numbers_run_from_zero_unbound


def _record(tmp_path: Path, payload, run="000001", name="b1_step_placement_unpinned.json"):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    doc = payload if isinstance(payload, dict) else {"probes": payload}
    (gate / name).write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def _probe(index, t_s=1.0):
    return {"i": index, "t_s": t_s, "placement": {"t0": 3}}


def _run(count):
    return [_probe(index, index + 1.0) for index in range(count)]


def test_a_run_numbered_from_zero_passes(arm, tmp_path):
    assert arm(_record(tmp_path, _run(4))) == []


def test_a_single_probe_zero_passes(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(0)])) == []


def test_a_gap_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, [_probe(0), _probe(2)]))
    assert len(bad) == 1
    assert "instead of 0..1" in bad[0]


def test_a_run_not_starting_at_zero_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, [_probe(1), _probe(2), _probe(3)]))
    assert len(bad) == 1
    assert "instead of 0..2" in bad[0]


def test_a_repeated_number_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, [_probe(0), _probe(1), _probe(1), _probe(2)]))
    assert len(bad) == 1


def test_a_break_names_the_numbers_it_read(arm, tmp_path):
    bad = arm(_record(tmp_path, [_probe(0), _probe(5)]))
    assert "[0, 5]" in bad[0]


def test_a_break_names_the_file(arm, tmp_path):
    bad = arm(_record(tmp_path, [_probe(3)]))
    assert "000001/b1_step_placement_unpinned.json" in bad[0]


def test_a_missing_gates_directory_passes(arm, tmp_path):
    assert arm(tmp_path) == []


def test_no_probe_records_pass(arm, tmp_path):
    assert arm(_record(tmp_path, [{"t_s": 1.0, "placement": {"t0": 3}}])) == []


def test_a_text_number_is_not_read(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(0), {"i": "1", "t_s": 2.0, "placement": {"t0": 3}}])) == []


def test_a_boolean_number_is_not_read(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(0), {"i": True, "t_s": 2.0, "placement": {"t0": 3}}])) == []


def test_a_float_number_is_not_read(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(0), {"i": 1.0, "t_s": 2.0, "placement": {"t0": 3}}])) == []


def test_a_block_without_a_placement_is_not_read(arm, tmp_path):
    assert arm(_record(tmp_path, [{"i": 7, "t_s": 2.0}])) == []


def test_two_runs_are_judged_apart(arm, tmp_path):
    payload = {"first": [_probe(0), _probe(1)], "second": [_probe(0), _probe(2)]}
    bad = arm(_record(tmp_path, payload))
    assert len(bad) == 1
    assert "/second" in bad[0]


def test_one_break_per_offending_run(arm, tmp_path):
    payload = {"first": [_probe(1)], "second": [_probe(0), _probe(3)]}
    assert len(arm(_record(tmp_path, payload))) == 2


def test_a_second_file_is_judged_apart(arm, tmp_path):
    _record(tmp_path, _run(3), run="000001")
    bad = arm(_record(tmp_path, [_probe(0), _probe(2)], run="000002", name="b2_step_placement_pinned.json"))
    assert len(bad) == 1
    assert "000002/b2_step_placement_pinned.json" in bad[0]


def test_a_long_run_from_zero_passes(arm, tmp_path):
    assert arm(_record(tmp_path, _run(20))) == []
