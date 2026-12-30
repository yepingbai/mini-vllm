"""Tests for the arm that reads a placement run's affinity for gaps."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_placement_run_declares_an_affinity_without_a_gap_unbound as arm,
)


def write(root: Path, name: str, doc) -> Path:
    gates = root / "benchmarks" / "results" / "gates" / name
    gates.mkdir(parents=True, exist_ok=True)
    path = gates / "b1_step_placement_unpinned.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


def run_doc(affinity):
    return {"windows": 20, "rows": [{"i": 0, "placement": {"1": 0}}], "affinity": affinity}


def test_missing_gates_directory_is_not_a_break(tmp_path):
    assert arm(str(tmp_path)) == []


def test_a_run_without_an_affinity_is_not_judged(tmp_path):
    write(tmp_path, "082007", {"windows": 20})
    assert arm(str(tmp_path)) == []


def test_an_affinity_that_is_not_a_list_is_not_judged(tmp_path):
    write(tmp_path, "082007", run_doc("0-31"))
    assert arm(str(tmp_path)) == []


def test_an_affinity_holding_a_non_integer_is_not_judged(tmp_path):
    write(tmp_path, "082007", run_doc([0, 1, "2"]))
    assert arm(str(tmp_path)) == []


def test_an_affinity_holding_a_boolean_is_not_judged(tmp_path):
    write(tmp_path, "082007", run_doc([0, True, 2]))
    assert arm(str(tmp_path)) == []


def test_an_empty_affinity_is_not_a_break(tmp_path):
    write(tmp_path, "082007", run_doc([]))
    assert arm(str(tmp_path)) == []


def test_a_single_cpu_affinity_is_not_a_break(tmp_path):
    write(tmp_path, "082007", run_doc([7]))
    assert arm(str(tmp_path)) == []


def test_consecutive_cpus_are_not_a_break(tmp_path):
    write(tmp_path, "082007", run_doc([0, 1, 2, 3]))
    assert arm(str(tmp_path)) == []


def test_an_affinity_out_of_order_but_consecutive_is_not_a_break(tmp_path):
    write(tmp_path, "082007", run_doc([3, 1, 0, 2]))
    assert arm(str(tmp_path)) == []


def test_an_affinity_starting_away_from_zero_is_not_a_break(tmp_path):
    write(tmp_path, "082007", run_doc([4, 5, 6]))
    assert arm(str(tmp_path)) == []


def test_an_affinity_with_a_repeat_is_not_a_break(tmp_path):
    write(tmp_path, "082007", run_doc([1, 1, 2]))
    assert arm(str(tmp_path)) == []


def test_a_gap_is_a_break(tmp_path):
    write(tmp_path, "082007", run_doc([0, 1, 3]))
    assert arm(str(tmp_path)) == [
        "082007/b1_step_placement_unpinned.json: leaves a gap between cpu 1 and "
        "cpu 3 in the affinity it declares"
    ]


def test_a_gap_before_the_first_neighbour_is_a_break(tmp_path):
    write(tmp_path, "083004", run_doc([5, 9]))
    assert arm(str(tmp_path)) == [
        "083004/b1_step_placement_unpinned.json: leaves a gap between cpu 5 and "
        "cpu 9 in the affinity it declares"
    ]


def test_only_the_first_gap_is_reported_per_run(tmp_path):
    write(tmp_path, "082007", run_doc([0, 4, 9]))
    assert len(arm(str(tmp_path))) == 1


def test_each_run_is_judged_on_its_own(tmp_path):
    write(tmp_path, "082007", run_doc([0, 1]))
    write(tmp_path, "083004", run_doc([0, 2]))
    assert arm(str(tmp_path)) == [
        "083004/b1_step_placement_unpinned.json: leaves a gap between cpu 0 and "
        "cpu 2 in the affinity it declares"
    ]


def test_any_artifact_that_declares_an_affinity_is_judged(tmp_path):
    gates = tmp_path / "benchmarks" / "results" / "gates" / "082007"
    gates.mkdir(parents=True)
    (gates / "gate.json").write_text(json.dumps({"affinity": [0, 5]}), encoding="utf-8")
    assert arm(str(tmp_path)) == [
        "082007/gate.json: leaves a gap between cpu 0 and cpu 5 in the affinity it declares"
    ]


def test_a_document_that_is_not_an_object_is_not_judged(tmp_path):
    gates = tmp_path / "benchmarks" / "results" / "gates" / "082007"
    gates.mkdir(parents=True)
    (gates / "b1_step_placement_unpinned.json").write_text("[1, 2]", encoding="utf-8")
    assert arm(str(tmp_path)) == []
