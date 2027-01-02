"""Tests for the arm that reads the placement runs' declared affinities for agreement."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_placement_runs_probe_one_affinity_unbound as arm,
)


def write(root: Path, name: str, doc) -> Path:
    gates = root / "benchmarks" / "results" / "gates" / name
    gates.mkdir(parents=True, exist_ok=True)
    path = gates / "b1_step_placement_unpinned.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


def run_doc(affinity):
    return {"windows": 20, "affinity": affinity}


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
    write(tmp_path, "082007", run_doc([0, True]))
    assert arm(str(tmp_path)) == []


def test_an_empty_affinity_is_not_judged(tmp_path):
    write(tmp_path, "082007", run_doc([]))
    write(tmp_path, "083004", run_doc([0, 1]))
    assert arm(str(tmp_path)) == []


def test_one_run_alone_is_not_a_break(tmp_path):
    write(tmp_path, "082007", run_doc([0, 1, 2]))
    assert arm(str(tmp_path)) == []


def test_two_runs_declaring_the_same_affinity_are_not_a_break(tmp_path):
    write(tmp_path, "082007", run_doc([0, 1, 2]))
    write(tmp_path, "083004", run_doc([0, 1, 2]))
    assert arm(str(tmp_path)) == []


def test_an_affinity_read_out_of_order_is_the_same_ground(tmp_path):
    write(tmp_path, "082007", run_doc([0, 1, 2]))
    write(tmp_path, "083004", run_doc([2, 0, 1]))
    assert arm(str(tmp_path)) == []


def test_an_affinity_with_a_repeat_is_the_same_ground(tmp_path):
    write(tmp_path, "082007", run_doc([0, 1, 2]))
    write(tmp_path, "083004", run_doc([0, 1, 1, 2]))
    assert arm(str(tmp_path)) == []


def test_a_second_run_on_a_narrower_ground_is_a_break(tmp_path):
    write(tmp_path, "082007", run_doc([0, 1, 2]))
    write(tmp_path, "083004", run_doc([0, 1]))
    assert arm(str(tmp_path)) == [
        "083004/b1_step_placement_unpinned.json: declares 2 cpus where "
        "082007/b1_step_placement_unpinned.json declares 3, so the runs were not "
        "measured on the same affinity"
    ]


def test_a_second_run_on_the_same_count_but_other_cpus_is_a_break(tmp_path):
    write(tmp_path, "082007", run_doc([0, 1, 2]))
    write(tmp_path, "083004", run_doc([0, 1, 5]))
    assert len(arm(str(tmp_path))) == 1


def test_a_non_artifact_carrying_an_affinity_is_compared_too(tmp_path):
    gates = tmp_path / "benchmarks" / "results" / "gates" / "082007"
    gates.mkdir(parents=True)
    (gates / "b1_step_placement_unpinned.json").write_text(
        json.dumps({"affinity": [0, 1]}), encoding="utf-8")
    (gates / "other.json").write_text(json.dumps({"affinity": [0, 1, 2]}), encoding="utf-8")
    assert arm(str(tmp_path)) == [
        "082007/other.json: declares 3 cpus where 082007/b1_step_placement_unpinned.json "
        "declares 2, so the runs were not measured on the same affinity"
    ]


def test_only_the_first_disagreement_is_reported(tmp_path):
    write(tmp_path, "082007", run_doc([0, 1]))
    write(tmp_path, "083004", run_doc([0, 1, 2]))
    write(tmp_path, "083005", run_doc([0, 1, 2, 3]))
    assert len(arm(str(tmp_path))) == 1


def test_a_document_that_is_not_an_object_is_not_judged(tmp_path):
    gates = tmp_path / "benchmarks" / "results" / "gates" / "082007"
    gates.mkdir(parents=True)
    (gates / "b1_step_placement_unpinned.json").write_text("[1, 2]", encoding="utf-8")
    assert arm(str(tmp_path)) == []


def test_the_first_run_in_name_order_is_the_reference(tmp_path):
    write(tmp_path, "010000", run_doc([4, 5]))
    write(tmp_path, "083004", run_doc([4, 5]))
    assert arm(str(tmp_path)) == []


def test_a_run_declaring_more_cpus_is_a_break(tmp_path):
    write(tmp_path, "082007", run_doc([0, 1]))
    write(tmp_path, "083004", run_doc([0, 1, 2, 3]))
    assert arm(str(tmp_path)) == [
        "083004/b1_step_placement_unpinned.json: declares 4 cpus where "
        "082007/b1_step_placement_unpinned.json declares 2, so the runs were not "
        "measured on the same affinity"
    ]
