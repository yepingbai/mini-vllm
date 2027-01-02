"""Tests for the arm that reads a placement run's change list for ascending order."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_placement_run_lists_its_placement_changes_in_ascending_order_unbound as arm,
)


def write(root: Path, name: str, doc) -> Path:
    gates = root / "benchmarks" / "results" / "gates" / name
    gates.mkdir(parents=True, exist_ok=True)
    path = gates / "b1_step_placement_unpinned.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


def run_doc(changes):
    return {"windows": 20, "placement_changes_at": changes}


def test_missing_gates_directory_is_not_a_break(tmp_path):
    assert arm(str(tmp_path)) == []


def test_a_run_without_a_change_list_is_not_judged(tmp_path):
    write(tmp_path, "082007", {"windows": 20})
    assert arm(str(tmp_path)) == []


def test_a_change_list_that_is_not_a_list_is_not_judged(tmp_path):
    write(tmp_path, "082007", {"placement_changes_at": "1,2"})
    assert arm(str(tmp_path)) == []


def test_a_change_list_holding_a_non_integer_is_not_judged(tmp_path):
    write(tmp_path, "082007", {"placement_changes_at": [1, "2"]})
    assert arm(str(tmp_path)) == []


def test_a_change_list_holding_a_boolean_is_not_judged(tmp_path):
    write(tmp_path, "082007", {"placement_changes_at": [True, False]})
    assert arm(str(tmp_path)) == []


def test_an_empty_change_list_is_clean(tmp_path):
    write(tmp_path, "082007", run_doc([]))
    assert arm(str(tmp_path)) == []


def test_a_single_change_is_clean(tmp_path):
    write(tmp_path, "082007", run_doc([4]))
    assert arm(str(tmp_path)) == []


def test_an_ascending_change_list_is_clean(tmp_path):
    write(tmp_path, "082007", run_doc([1, 2, 3, 9, 10]))
    assert arm(str(tmp_path)) == []


def test_a_change_list_starting_at_zero_is_clean(tmp_path):
    write(tmp_path, "083004", run_doc([0, 2, 3]))
    assert arm(str(tmp_path)) == []


def test_a_step_back_is_reported(tmp_path):
    write(tmp_path, "082007", run_doc([3, 2]))
    bad = arm(str(tmp_path))
    assert len(bad) == 1
    assert "do not ascend" in bad[0]


def test_a_repeated_probe_is_reported(tmp_path):
    write(tmp_path, "082007", run_doc([4, 4]))
    assert len(arm(str(tmp_path))) == 1


def test_the_message_names_the_two_probes(tmp_path):
    write(tmp_path, "082007", run_doc([7, 5]))
    bad = arm(str(tmp_path))[0]
    assert "probe 5" in bad and "probe 7" in bad


def test_the_message_names_the_run_directory(tmp_path):
    write(tmp_path, "083004", run_doc([9, 8]))
    assert "083004" in arm(str(tmp_path))[0]


def test_a_disordered_list_is_reported_once(tmp_path):
    write(tmp_path, "082007", run_doc([1, 5, 2, 3, 0]))
    assert len(arm(str(tmp_path))) == 1


def test_only_the_run_that_steps_back_is_reported(tmp_path):
    write(tmp_path, "082007", run_doc([1, 2, 3]))
    write(tmp_path, "083004", run_doc([1, 0]))
    bad = arm(str(tmp_path))
    assert len(bad) == 1
    assert "083004" in bad[0]


def test_a_negative_probe_number_in_order_is_not_an_order_break(tmp_path):
    write(tmp_path, "082007", run_doc([-2, -1, 0]))
    assert arm(str(tmp_path)) == []


def test_a_long_ascending_list_is_clean(tmp_path):
    write(tmp_path, "082007", run_doc(list(range(1, 20))))
    assert arm(str(tmp_path)) == []
