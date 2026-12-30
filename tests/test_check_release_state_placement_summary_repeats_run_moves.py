"""Tests for the arm that reads a summary's moves against the run it summarises."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_placement_summary_repeats_the_moves_its_run_recorded_unbound as arm,
)


def round_dir(root: Path, name: str) -> Path:
    directory = root / "benchmarks" / "results" / "gates" / name
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def write_summary(directory: Path, moved) -> None:
    (directory / "b1_step_placement_summary.json").write_text(
        json.dumps({"windows": len(moved), "moved": moved}), encoding="utf-8")


def write_run(directory: Path, counts) -> None:
    rows = [{"i": i, "n_threads_moved_since_last": c} for i, c in enumerate(counts)]
    (directory / "b1_step_placement_unpinned.json").write_text(
        json.dumps({"windows": len(counts), "rows": rows}), encoding="utf-8")


def test_missing_gates_directory_is_not_a_break(tmp_path):
    assert arm(str(tmp_path)) == []


def test_a_round_without_a_summary_is_not_judged(tmp_path):
    write_run(round_dir(tmp_path, "082007"), [0, 1])
    assert arm(str(tmp_path)) == []


def test_a_round_without_a_run_is_not_judged(tmp_path):
    write_summary(round_dir(tmp_path, "082007"), [0, 1])
    assert arm(str(tmp_path)) == []


def test_a_summary_without_moves_is_not_judged(tmp_path):
    directory = round_dir(tmp_path, "082007")
    write_run(directory, [0, 1])
    (directory / "b1_step_placement_summary.json").write_text(
        json.dumps({"windows": 2}), encoding="utf-8")
    assert arm(str(tmp_path)) == []


def test_moves_that_are_not_a_list_are_not_judged(tmp_path):
    directory = round_dir(tmp_path, "082007")
    write_run(directory, [0, 1])
    (directory / "b1_step_placement_summary.json").write_text(
        json.dumps({"windows": 2, "moved": "0,1"}), encoding="utf-8")
    assert arm(str(tmp_path)) == []


def test_a_move_series_holding_a_non_integer_is_not_judged(tmp_path):
    directory = round_dir(tmp_path, "082007")
    write_run(directory, [0, 1])
    write_summary(directory, [0, "1"])
    assert arm(str(tmp_path)) == []


def test_a_run_without_rows_is_not_judged(tmp_path):
    directory = round_dir(tmp_path, "082007")
    write_summary(directory, [0])
    (directory / "b1_step_placement_unpinned.json").write_text(
        json.dumps({"windows": 1}), encoding="utf-8")
    assert arm(str(tmp_path)) == []


def test_a_run_row_without_a_whole_move_count_is_not_judged(tmp_path):
    directory = round_dir(tmp_path, "082007")
    write_summary(directory, [0, 1])
    (directory / "b1_step_placement_unpinned.json").write_text(
        json.dumps({"windows": 2, "rows": [{"n_threads_moved_since_last": 0}, {"n_threads_moved_since_last": "1"}]}),
        encoding="utf-8")
    assert arm(str(tmp_path)) == []


def test_matching_moves_are_not_a_break(tmp_path):
    directory = round_dir(tmp_path, "082007")
    write_run(directory, [0, 2, 1])
    write_summary(directory, [0, 2, 1])
    assert arm(str(tmp_path)) == []


def test_an_empty_round_is_not_a_break(tmp_path):
    directory = round_dir(tmp_path, "082007")
    write_run(directory, [])
    write_summary(directory, [])
    assert arm(str(tmp_path)) == []


def test_a_move_count_that_differs_is_a_break(tmp_path):
    directory = round_dir(tmp_path, "082007")
    write_run(directory, [0, 2, 1])
    write_summary(directory, [0, 3, 1])
    assert arm(str(tmp_path)) == [
        "082007: files 3 moves at window 1 where its run recorded 2"
    ]


def test_a_short_move_series_is_a_break(tmp_path):
    directory = round_dir(tmp_path, "082007")
    write_run(directory, [0, 2, 1])
    write_summary(directory, [0, 2])
    assert arm(str(tmp_path)) == [
        "082007: files 2 move numbers where its run recorded 3 windows"
    ]


def test_a_long_move_series_is_a_break(tmp_path):
    directory = round_dir(tmp_path, "082007")
    write_run(directory, [0])
    write_summary(directory, [0, 1])
    assert arm(str(tmp_path)) == [
        "082007: files 2 move numbers where its run recorded 1 windows"
    ]


def test_only_the_first_differing_window_is_reported(tmp_path):
    directory = round_dir(tmp_path, "082007")
    write_run(directory, [0, 1, 1])
    write_summary(directory, [9, 9, 9])
    assert len(arm(str(tmp_path))) == 1


def test_each_round_is_judged_on_its_own(tmp_path):
    good = round_dir(tmp_path, "082007")
    write_run(good, [0, 1])
    write_summary(good, [0, 1])
    bad = round_dir(tmp_path, "083004")
    write_run(bad, [0, 1])
    write_summary(bad, [0, 0])
    assert arm(str(tmp_path)) == [
        "083004: files 0 moves at window 1 where its run recorded 1"
    ]


def test_a_summary_that_is_not_an_object_is_not_judged(tmp_path):
    directory = round_dir(tmp_path, "082007")
    write_run(directory, [0, 1])
    (directory / "b1_step_placement_summary.json").write_text("[1, 2]", encoding="utf-8")
    assert arm(str(tmp_path)) == []


def test_a_round_directory_with_neither_file_is_not_judged(tmp_path):
    round_dir(tmp_path, "082007")
    assert arm(str(tmp_path)) == []
