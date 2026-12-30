"""Tests for the arm that reads a placement summary's move buckets for their counts."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_placement_summary_files_the_move_counts_its_windows_hold_unbound as arm,
)


def write(root: Path, name: str, doc) -> Path:
    gates = root / "benchmarks" / "results" / "gates" / name
    gates.mkdir(parents=True, exist_ok=True)
    path = gates / "b1_step_placement_summary.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


def summary(moved, buckets):
    return {"windows": len(moved), "moved": moved, "by_moved": buckets}


def bucket(n):
    return {"n": n, "mean": 17.0, "sd_pct": None}


def test_missing_gates_directory_is_not_a_break(tmp_path):
    assert arm(str(tmp_path)) == []


def test_a_summary_without_buckets_is_not_judged(tmp_path):
    write(tmp_path, "082007", {"windows": 3, "moved": [0, 1, 2]})
    assert arm(str(tmp_path)) == []


def test_a_summary_without_a_moved_series_is_not_judged(tmp_path):
    write(tmp_path, "082007", {"windows": 3, "by_moved": {"0": bucket(3)}})
    assert arm(str(tmp_path)) == []


def test_buckets_that_are_not_an_object_are_not_judged(tmp_path):
    write(tmp_path, "082007", {"windows": 3, "moved": [0, 1], "by_moved": [1, 2]})
    assert arm(str(tmp_path)) == []


def test_a_moved_series_holding_a_non_integer_is_not_judged(tmp_path):
    write(tmp_path, "082007", summary([0, "1"], {"0": bucket(1), "1": bucket(1)}))
    assert arm(str(tmp_path)) == []


def test_a_bucket_that_is_not_an_object_is_not_judged(tmp_path):
    write(tmp_path, "082007", summary([0, 0], {"0": 2}))
    assert arm(str(tmp_path)) == []


def test_a_bucket_without_a_whole_count_is_not_judged(tmp_path):
    write(tmp_path, "082007", summary([0, 0], {"0": {"n": "2"}}))
    assert arm(str(tmp_path)) == []


def test_a_bucket_key_that_is_not_a_move_number_is_not_judged(tmp_path):
    write(tmp_path, "082007", summary([0, 0], {"all": bucket(9)}))
    assert arm(str(tmp_path)) == []


def test_matching_counts_are_not_a_break(tmp_path):
    write(tmp_path, "082007", summary([0, 0, 2], {"0": bucket(2), "2": bucket(1)}))
    assert arm(str(tmp_path)) == []


def test_a_bucket_count_above_the_series_is_a_break(tmp_path):
    write(tmp_path, "082007", summary([0, 0, 2], {"0": bucket(3), "2": bucket(1)}))
    assert arm(str(tmp_path)) == [
        "082007/b1_step_placement_summary.json: files 3 windows that moved 0 threads "
        "where its own series holds 2"
    ]


def test_a_bucket_count_below_the_series_is_a_break(tmp_path):
    write(tmp_path, "082007", summary([0, 0, 2], {"0": bucket(1), "2": bucket(1)}))
    assert arm(str(tmp_path)) == [
        "082007/b1_step_placement_summary.json: files 1 windows that moved 0 threads "
        "where its own series holds 2"
    ]


def test_only_the_first_disagreeing_bucket_is_reported(tmp_path):
    write(tmp_path, "082007", summary([0, 1, 1], {"0": bucket(9), "1": bucket(9)}))
    assert len(arm(str(tmp_path))) == 1


def test_a_bucket_with_no_windows_is_a_break(tmp_path):
    write(tmp_path, "082007", summary([0, 1], {"0": bucket(1), "1": bucket(1), "2": bucket(1)}))
    assert arm(str(tmp_path)) == [
        "082007/b1_step_placement_summary.json: files 1 windows that moved 2 threads "
        "where its own series holds 0"
    ]


def test_buckets_are_reported_in_key_order(tmp_path):
    write(tmp_path, "082007", summary([0, 1], {"0": bucket(0), "1": bucket(2)}))
    assert arm(str(tmp_path)) == [
        "082007/b1_step_placement_summary.json: files 0 windows that moved 0 threads "
        "where its own series holds 1"
    ]


def test_each_summary_is_judged_on_its_own(tmp_path):
    write(tmp_path, "082007", summary([0, 0], {"0": bucket(2)}))
    write(tmp_path, "083004", summary([0, 1], {"0": bucket(2), "1": bucket(1)}))
    assert len(arm(str(tmp_path))) == 1


def test_a_document_that_is_not_an_object_is_not_judged(tmp_path):
    gates = tmp_path / "benchmarks" / "results" / "gates" / "082007"
    gates.mkdir(parents=True)
    (gates / "b1_step_placement_summary.json").write_text("[1, 2]", encoding="utf-8")
    assert arm(str(tmp_path)) == []


def test_an_empty_moved_series_with_an_empty_bucket_set_is_not_a_break(tmp_path):
    write(tmp_path, "082007", summary([], {}))
    assert arm(str(tmp_path)) == []
