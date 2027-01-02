"""Tests for the arm that reads a summary's bucket keys against its move numbers."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_placement_summary_files_a_bucket_per_move_number_unbound as arm,
)


def write(root: Path, name: str, doc) -> Path:
    gates = root / "benchmarks" / "results" / "gates" / name
    gates.mkdir(parents=True, exist_ok=True)
    path = gates / "b1_step_placement_summary.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


def bucket(n=1):
    return {"n": n, "mean": 17.0, "sd_pct": None}


def summary(moved, buckets):
    return {"windows": len(moved), "moved": moved, "by_moved": buckets}


def test_missing_gates_directory_is_not_a_break(tmp_path):
    assert arm(str(tmp_path)) == []


def test_a_summary_without_buckets_is_not_judged(tmp_path):
    write(tmp_path, "082007", {"windows": 2, "moved": [0, 1]})
    assert arm(str(tmp_path)) == []


def test_a_summary_without_moves_is_not_judged(tmp_path):
    write(tmp_path, "082007", {"windows": 2, "by_moved": {"0": bucket()}})
    assert arm(str(tmp_path)) == []


def test_buckets_that_are_not_a_mapping_are_not_judged(tmp_path):
    write(tmp_path, "082007", {"windows": 2, "moved": [0, 1], "by_moved": [1]})
    assert arm(str(tmp_path)) == []


def test_a_moved_series_holding_a_non_integer_is_not_judged(tmp_path):
    write(tmp_path, "082007", summary([0, "1"], {"0": bucket(), "1": bucket()}))
    assert arm(str(tmp_path)) == []


def test_a_bucket_that_is_not_an_object_is_not_judged_as_a_key(tmp_path):
    write(tmp_path, "082007", summary([0], {"0": bucket(), "9": 3}))
    assert arm(str(tmp_path)) == []


def test_a_key_that_is_not_a_move_number_is_not_judged(tmp_path):
    write(tmp_path, "082007", summary([0], {"0": bucket(), "all": bucket()}))
    assert arm(str(tmp_path)) == []


def test_a_bucket_per_move_number_is_not_a_break(tmp_path):
    write(tmp_path, "082007", summary([0, 0, 2], {"0": bucket(2), "2": bucket(1)}))
    assert arm(str(tmp_path)) == []


def test_an_empty_series_with_no_buckets_is_not_a_break(tmp_path):
    write(tmp_path, "082007", summary([], {}))
    assert arm(str(tmp_path)) == []


def test_a_missing_bucket_is_a_break(tmp_path):
    write(tmp_path, "082007", summary([0, 1, 3], {"0": bucket(), "1": bucket()}))
    assert arm(str(tmp_path)) == [
        "082007/b1_step_placement_summary.json: files no bucket for the 3 threads "
        "its windows moved"
    ]


def test_a_bucket_no_window_reaches_is_a_break(tmp_path):
    write(tmp_path, "082007", summary([0, 1], {"0": bucket(), "1": bucket(), "2": bucket()}))
    assert arm(str(tmp_path)) == [
        "082007/b1_step_placement_summary.json: files a bucket for 2 threads "
        "its windows never moved"
    ]


def test_the_lowest_missing_move_number_is_reported(tmp_path):
    write(tmp_path, "082007", summary([4, 9], {"0": bucket()}))
    assert arm(str(tmp_path)) == [
        "082007/b1_step_placement_summary.json: files no bucket for the 4 threads "
        "its windows moved"
    ]


def test_the_lowest_unreached_bucket_is_reported(tmp_path):
    write(tmp_path, "082007", summary([0], {"0": bucket(), "5": bucket(), "8": bucket()}))
    assert arm(str(tmp_path)) == [
        "082007/b1_step_placement_summary.json: files a bucket for 5 threads "
        "its windows never moved"
    ]


def test_a_missing_bucket_is_reported_before_an_unreached_one(tmp_path):
    write(tmp_path, "082007", summary([0, 7], {"0": bucket(), "9": bucket()}))
    assert arm(str(tmp_path)) == [
        "082007/b1_step_placement_summary.json: files no bucket for the 7 threads "
        "its windows moved"
    ]


def test_each_summary_is_judged_on_its_own(tmp_path):
    write(tmp_path, "082007", summary([0], {"0": bucket()}))
    write(tmp_path, "083004", summary([0, 2], {"0": bucket()}))
    assert arm(str(tmp_path)) == [
        "083004/b1_step_placement_summary.json: files no bucket for the 2 threads "
        "its windows moved"
    ]


def test_a_document_that_is_not_an_object_is_not_judged(tmp_path):
    gates = tmp_path / "benchmarks" / "results" / "gates" / "082007"
    gates.mkdir(parents=True)
    (gates / "b1_step_placement_summary.json").write_text("[1, 2]", encoding="utf-8")
    assert arm(str(tmp_path)) == []


def test_a_bucket_key_written_with_a_decimal_value_is_the_same_number(tmp_path):
    write(tmp_path, "082007", summary([1], {1: bucket()}))
    assert arm(str(tmp_path)) == []
