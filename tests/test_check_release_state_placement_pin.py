"""Arm 613: a placement probe keeps the pin state its file name claims."""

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
    return checked._a_placement_probe_keeps_the_pin_state_its_file_names_unbound


def _record(tmp_path: Path, payload, run="000001", name="b1_step_placement_unpinned.json"):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    doc = payload if isinstance(payload, dict) else {"probes": payload}
    (gate / name).write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def _probe(pinned, threads=2):
    return {"placement": {f"t{i}": 3 + i for i in range(threads)}, "pinned": pinned}


def test_an_unpinned_file_with_false_passes(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(False)])) == []


def test_a_pinned_file_with_true_passes(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(True)], name="b1_step_placement_pinned.json")) == []


def test_a_true_in_an_unpinned_file_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, [_probe(True)]))
    assert len(bad) == 1
    assert "pinned is True in a file whose name claims False" in bad[0]


def test_a_false_in_a_pinned_file_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, [_probe(False)], name="b1_step_placement_pinned.json"))
    assert len(bad) == 1
    assert "pinned is False in a file whose name claims True" in bad[0]


def test_one_break_per_record(arm, tmp_path):
    bad = arm(_record(tmp_path, [_probe(True), _probe(True)]))
    assert len(bad) == 2


def test_a_file_named_for_neither_state_is_not_judged(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(True)], name="b1_step_placement.json")) == []


def test_a_suffix_after_the_pin_word_is_not_judged(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(True)], name="b1_step_placement_unpinned_notes.json")) == []


def test_a_non_boolean_flag_is_not_judged(arm, tmp_path):
    assert arm(_record(tmp_path, [{"placement": {"t0": 3}, "pinned": "yes"}])) == []


def test_a_missing_flag_is_not_judged(arm, tmp_path):
    assert arm(_record(tmp_path, [{"placement": {"t0": 3}}])) == []


def test_a_record_without_placement_is_not_judged(arm, tmp_path):
    assert arm(_record(tmp_path, [{"pinned": True}])) == []


def test_an_empty_mapping_is_still_read(arm, tmp_path):
    assert len(arm(_record(tmp_path, [{"placement": {}, "pinned": True}]))) == 1


def test_two_runs_are_each_read(arm, tmp_path):
    _record(tmp_path, [_probe(True)], run="000001")
    _record(tmp_path, [_probe(True)], run="000002")
    assert len(arm(tmp_path)) == 2


def test_a_malformed_record_file_is_skipped(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates/000001"
    gate.mkdir(parents=True)
    (gate / "b1_step_placement_unpinned.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_nested_record_is_read(arm, tmp_path):
    payload = {"steps": [{"b1": _probe(True)}]}
    bad = arm(_record(tmp_path, payload))
    assert len(bad) == 1


def test_the_path_named_is_the_file_that_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, [_probe(True)], run="000007", name="b1_step_placement_unpinned.json"))
    assert "000007/b1_step_placement_unpinned.json" in bad[0]


def test_a_tree_with_no_gates_dir_passes(arm, tmp_path):
    assert arm(tmp_path) == []


def test_an_unpinned_file_with_many_false_passes(arm, tmp_path):
    assert arm(_record(tmp_path, [_probe(False, threads=17)])) == []
