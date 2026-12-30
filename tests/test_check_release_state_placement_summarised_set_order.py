"""Tests for the arm that reads a placement run's summarised cpu sets' order."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_placement_run_files_each_summarised_set_in_ascending_order_unbound as arm,
)


def write(root: Path, name: str, doc) -> Path:
    gates = root / "benchmarks" / "results" / "gates" / name
    gates.mkdir(parents=True, exist_ok=True)
    path = gates / "b1_step_placement_unpinned.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


def run_doc(sets):
    return {"threads": 8, "windows": len(sets), "distinct_cpu_sets": sets}


def test_missing_gates_directory_is_not_a_break(tmp_path):
    assert arm(str(tmp_path)) == []


def test_a_run_without_a_summary_is_not_judged(tmp_path):
    write(tmp_path, "082007", {"threads": 8, "rows": []})
    assert arm(str(tmp_path)) == []


def test_a_run_whose_summary_is_not_a_list_is_not_judged(tmp_path):
    write(tmp_path, "082007", {"distinct_cpu_sets": "0,1,2"})
    assert arm(str(tmp_path)) == []


def test_ascending_sets_are_clean(tmp_path):
    write(tmp_path, "082007", run_doc([[0, 1, 2, 3], [1, 4, 9]]))
    assert arm(str(tmp_path)) == []


def test_an_out_of_order_set_is_reported(tmp_path):
    write(tmp_path, "082007", run_doc([[0, 2, 1, 3]]))
    bad = arm(str(tmp_path))
    assert len(bad) == 1
    assert "out of" in bad[0] and "ascending order" in bad[0]


def test_the_message_names_the_set_it_filed(tmp_path):
    write(tmp_path, "083004", run_doc([[5, 3]]))
    bad = arm(str(tmp_path))
    assert len(bad) == 1
    assert "[5, 3]" in bad[0]


def test_the_message_names_the_run_directory(tmp_path):
    write(tmp_path, "083004", run_doc([[5, 3]]))
    assert "083004" in arm(str(tmp_path))[0]


def test_a_descending_set_is_reported(tmp_path):
    write(tmp_path, "082007", run_doc([[9, 4, 1]]))
    assert len(arm(str(tmp_path))) == 1


def test_two_entries_swapped_are_reported(tmp_path):
    write(tmp_path, "082007", run_doc([[0, 1, 3, 2, 4]]))
    assert len(arm(str(tmp_path))) == 1


def test_two_unsorted_sets_are_reported_twice(tmp_path):
    write(tmp_path, "082007", run_doc([[1, 0], [3, 2]]))
    assert len(arm(str(tmp_path))) == 2


def test_one_bad_set_among_good_ones_is_reported_once(tmp_path):
    write(tmp_path, "082007", run_doc([[0, 1, 2], [0, 2, 1], [3, 4, 5]]))
    assert len(arm(str(tmp_path))) == 1


def test_a_single_cpu_set_is_clean(tmp_path):
    write(tmp_path, "082007", run_doc([[7]]))
    assert arm(str(tmp_path)) == []


def test_an_empty_set_is_clean(tmp_path):
    write(tmp_path, "082007", run_doc([[]]))
    assert arm(str(tmp_path)) == []


def test_an_entry_that_is_not_a_list_is_skipped(tmp_path):
    write(tmp_path, "082007", run_doc([[2, 1], "0,1", None]))
    bad = arm(str(tmp_path))
    assert len(bad) == 1
    assert "[2, 1]" in bad[0]


def test_an_entry_with_a_non_integer_cpu_is_skipped(tmp_path):
    write(tmp_path, "082007", run_doc([[2.5, 1], [True, 0]]))
    assert arm(str(tmp_path)) == []


def test_a_repeated_cpu_in_order_is_not_a_break(tmp_path):
    write(root := tmp_path, "082007", run_doc([[1, 1, 2]]))
    assert arm(str(root)) == []


def test_only_the_run_that_files_an_unsorted_set_is_reported(tmp_path):
    write(tmp_path, "082007", run_doc([[0, 1]]))
    write(tmp_path, "083004", run_doc([[0, 2, 1]]))
    bad = arm(str(tmp_path))
    assert len(bad) == 1
    assert "083004" in bad[0]
