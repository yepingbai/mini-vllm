"""Arm 614: a later placement probe is not filed with an earlier elapsed time."""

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
    return checked._a_placement_probe_times_do_not_go_backwards_unbound


def _record(tmp_path: Path, payload, run="000001", name="b1_step_placement_unpinned.json"):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    doc = payload if isinstance(payload, dict) else {"probes": payload}
    (gate / name).write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def _probe(index, t_s):
    return {"i": index, "t_s": t_s, "placement": {"t0": 3}}


def test_a_rising_pair_passes(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(0, 1.2), _probe(1, 2.4)])) == []


def test_a_flat_pair_passes(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(0, 1.2), _probe(1, 1.2)])) == []


def test_a_falling_pair_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, [_probe(0, 2.5), _probe(1, 1.1)]))
    assert len(bad) == 1
    assert "probe 1 is filed at t_s=1.1 after probe 0 at t_s=2.5" in bad[0]


def test_integer_times_pass(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(0, 1), _probe(1, 2)])) == []


def test_one_break_per_reversal(arm, tmp_path):
    payload = [_probe(0, 3.0), _probe(1, 2.0), _probe(2, 1.0)]
    assert len(arm(_record(tmp_path, payload))) == 2


def test_a_single_probe_is_not_judged(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(0, 5.0)])) == []


def test_a_hole_in_the_numbering_is_not_judged(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(0, 3.0), _probe(2, 1.0)])) == []


def test_a_missing_time_is_not_judged(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(0, 3.0), {"i": 1, "placement": {"t0": 3}}])) == []


def test_a_non_numeric_time_is_not_judged(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(0, 3.0), {"i": 1, "t_s": "1.0", "placement": {"t0": 3}}])) == []


def test_a_non_integer_index_is_not_judged(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(0, 3.0), {"i": "1", "t_s": 1.0, "placement": {"t0": 3}}])) == []


def test_out_of_order_records_are_compared_by_number(arm, tmp_path):
    payload = [_probe(1, 1.0), _probe(0, 3.0)]
    bad = arm(_record(tmp_path, payload))
    assert len(bad) == 1


def test_two_files_are_each_read(arm, tmp_path):
    payload = [_probe(0, 3.0), _probe(1, 1.0)]
    _record(tmp_path, payload, name="a.json")
    _record(tmp_path, payload, name="b.json")
    assert len(arm(tmp_path)) == 2


def test_two_lists_in_one_file_are_each_read(arm, tmp_path):
    payload = {
        "run_a": [_probe(0, 3.0), _probe(1, 1.0)],
        "run_b": [_probe(0, 3.0), _probe(1, 1.0)],
    }
    assert len(arm(_record(tmp_path, payload))) == 2


def test_a_malformed_file_is_skipped(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates/000001"
    gate.mkdir(parents=True)
    (gate / "b1_step_placement_unpinned.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_tree_with_no_gates_dir_passes(arm, tmp_path):
    assert arm(tmp_path) == []


def test_the_path_named_is_the_file_that_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, [_probe(0, 9.0), _probe(1, 0.5)], run="000009"))
    assert "000009/b1_step_placement_unpinned.json" in bad[0]


def test_a_long_rising_run_passes(arm, tmp_path):
    payload = [_probe(i, 1.0 + i) for i in range(17)]
    assert arm(_record(tmp_path, payload)) == []
