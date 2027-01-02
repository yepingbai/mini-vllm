"""Arm 599: a timed path intersection names files the record says it changed."""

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
    return checked._a_timed_path_intersection_is_files_the_record_changed_unbound


def _record(tmp_path: Path, payload, run="000001", name="timed_path_proof.json"):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / name).write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def test_a_subset_passes(arm, tmp_path):
    root = _record(tmp_path, {
        "timed_path_intersection": ["mini_vllm/layers/layernorm.py"],
        "changed_files_this_cycle": ["mini_vllm/layers/layernorm.py", "docs/x.md"],
    })
    assert arm(root) == []


def test_an_empty_intersection_passes(arm, tmp_path):
    root = _record(tmp_path, {
        "timed_path_intersection": [],
        "changed_files_this_cycle": ["docs/x.md"],
    })
    assert arm(root) == []


def test_an_empty_change_list_with_an_empty_intersection_passes(arm, tmp_path):
    root = _record(tmp_path, {"timed_path_intersection": [], "changed_files_this_cycle": []})
    assert arm(root) == []


def test_two_records_pass(arm, tmp_path):
    _record(tmp_path, {
        "timed_path_intersection": ["a.py"],
        "changed_files_this_cycle": ["a.py"],
    })
    _record(tmp_path, {
        "timed_path_intersection": ["b.py"],
        "changed_files_this_cycle": ["b.py"],
    }, run="000002")
    assert arm(tmp_path) == []


def test_a_file_the_change_list_misses_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, {
        "timed_path_intersection": ["mini_vllm/engine/scheduler.py"],
        "changed_files_this_cycle": ["docs/x.md"],
    }))
    assert len(bad) == 1 and "000001/timed_path_proof.json" in bad[0]


def test_the_message_names_the_stray_file(arm, tmp_path):
    bad = arm(_record(tmp_path, {
        "timed_path_intersection": ["mini_vllm/engine/scheduler.py"],
        "changed_files_this_cycle": ["docs/x.md"],
    }))
    assert "mini_vllm/engine/scheduler.py" in bad[0]


def test_the_message_counts_the_strays(arm, tmp_path):
    bad = arm(_record(tmp_path, {
        "timed_path_intersection": ["a.py", "b.py"],
        "changed_files_this_cycle": ["c.py"],
    }))
    assert "2 file(s)" in bad[0]


def test_one_stray_among_known_files_breaks(arm, tmp_path):
    bad = arm(_record(tmp_path, {
        "timed_path_intersection": ["a.py", "b.py"],
        "changed_files_this_cycle": ["a.py"],
    }))
    assert len(bad) == 1 and "b.py" in bad[0]


def test_a_proof_without_an_intersection_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"changed_files_this_cycle": ["a.py"]})) == []


def test_a_proof_without_a_change_list_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"timed_path_intersection": ["a.py"]})) == []


def test_an_intersection_that_is_not_a_list_is_skipped(arm, tmp_path):
    root = _record(tmp_path, {"timed_path_intersection": "a.py", "changed_files_this_cycle": ["a.py"]})
    assert arm(root) == []


def test_a_change_list_that_is_not_a_list_is_skipped(arm, tmp_path):
    root = _record(tmp_path, {"timed_path_intersection": ["a.py"], "changed_files_this_cycle": "a.py"})
    assert arm(root) == []


def test_a_non_string_entry_is_skipped(arm, tmp_path):
    root = _record(tmp_path, {"timed_path_intersection": [1], "changed_files_this_cycle": ["a.py"]})
    assert arm(root) == []


def test_a_non_string_change_entry_is_skipped(arm, tmp_path):
    root = _record(tmp_path, {"timed_path_intersection": ["a.py"], "changed_files_this_cycle": [1]})
    assert arm(root) == []


def test_a_document_that_is_not_an_object_is_skipped(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates/000001"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "timed_path_proof.json").write_text(json.dumps(["a.py"]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_missing_gates_directory_passes(arm, tmp_path):
    assert arm(tmp_path) == []


def test_every_other_json_is_ignored(arm, tmp_path):
    root = _record(tmp_path, {"timed_path_intersection": ["a.py"]})
    gate = root / "benchmarks/results/gates/000001"
    (gate / "ledger.json").write_text(json.dumps({
        "timed_path_intersection": ["a.py"],
        "changed_files_this_cycle": [],
    }), encoding="utf-8")
    assert arm(root) == []


def test_both_records_are_reported(arm, tmp_path):
    _record(tmp_path, {
        "timed_path_intersection": ["a.py"],
        "changed_files_this_cycle": [],
    })
    _record(tmp_path, {
        "timed_path_intersection": ["b.py"],
        "changed_files_this_cycle": [],
    }, run="000002")
    assert len(arm(tmp_path)) == 2
