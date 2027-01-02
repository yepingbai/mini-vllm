"""Tests for the arm that reads a summary's rates and move numbers against its windows."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_placement_summary_files_one_entry_per_window_unbound as arm,
)


def write(root: Path, name: str, doc) -> Path:
    gates = root / "benchmarks" / "results" / "gates" / name
    gates.mkdir(parents=True, exist_ok=True)
    path = gates / "b1_step_placement_summary.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


def test_missing_gates_directory_is_not_a_break(tmp_path):
    assert arm(str(tmp_path)) == []


def test_a_summary_without_a_window_count_is_not_judged(tmp_path):
    write(tmp_path, "082007", {"series": [1.0], "moved": [0]})
    assert arm(str(tmp_path)) == []


def test_a_window_count_that_is_not_a_whole_number_is_not_judged(tmp_path):
    write(tmp_path, "082007", {"windows": "2", "series": [1.0, 2.0]})
    assert arm(str(tmp_path)) == []


def test_a_window_count_that_is_a_boolean_is_not_judged(tmp_path):
    write(tmp_path, "082007", {"windows": True, "series": [1.0]})
    assert arm(str(tmp_path)) == []


def test_a_summary_without_a_series_is_not_judged(tmp_path):
    write(tmp_path, "082007", {"windows": 2, "moved": [0, 1]})
    assert arm(str(tmp_path)) == []


def test_a_series_that_is_not_a_list_is_not_judged(tmp_path):
    write(tmp_path, "082007", {"windows": 2, "series": "1,2"})
    assert arm(str(tmp_path)) == []


def test_moves_that_are_not_a_list_are_not_judged(tmp_path):
    write(tmp_path, "082007", {"windows": 2, "series": [1.0, 2.0], "moved": "0,1"})
    assert arm(str(tmp_path)) == []


def test_a_summary_without_moves_is_judged_on_its_series(tmp_path):
    write(tmp_path, "082007", {"windows": 2, "series": [1.0, 2.0]})
    assert arm(str(tmp_path)) == []


def test_one_entry_per_window_is_not_a_break(tmp_path):
    write(tmp_path, "082007", {"windows": 3, "series": [1.0, 2.0, 3.0], "moved": [0, 1, 2]})
    assert arm(str(tmp_path)) == []


def test_zero_windows_with_empty_lists_is_not_a_break(tmp_path):
    write(tmp_path, "082007", {"windows": 0, "series": [], "moved": []})
    assert arm(str(tmp_path)) == []


def test_a_short_series_is_a_break(tmp_path):
    write(tmp_path, "082007", {"windows": 3, "series": [1.0, 2.0], "moved": [0, 1, 2]})
    assert arm(str(tmp_path)) == [
        "082007/b1_step_placement_summary.json: states 3 windows and files 2 rates, "
        "so the series does not line up with the windows"
    ]


def test_a_long_series_is_a_break(tmp_path):
    write(tmp_path, "082007", {"windows": 2, "series": [1.0, 2.0, 3.0]})
    assert arm(str(tmp_path)) == [
        "082007/b1_step_placement_summary.json: states 2 windows and files 3 rates, "
        "so the series does not line up with the windows"
    ]


def test_a_short_move_list_is_a_break(tmp_path):
    write(tmp_path, "082007", {"windows": 3, "series": [1.0, 2.0, 3.0], "moved": [0, 1]})
    assert arm(str(tmp_path)) == [
        "082007/b1_step_placement_summary.json: states 3 windows and files 2 move "
        "numbers, so the moves do not line up with the windows"
    ]


def test_a_long_move_list_is_a_break(tmp_path):
    write(tmp_path, "082007", {"windows": 1, "series": [1.0], "moved": [0, 1]})
    assert arm(str(tmp_path)) == [
        "082007/b1_step_placement_summary.json: states 1 windows and files 2 move "
        "numbers, so the moves do not line up with the windows"
    ]


def test_a_series_mismatch_is_reported_before_a_move_mismatch(tmp_path):
    write(tmp_path, "082007", {"windows": 3, "series": [1.0], "moved": [0]})
    assert len(arm(str(tmp_path))) == 1


def test_each_summary_is_judged_on_its_own(tmp_path):
    write(tmp_path, "082007", {"windows": 2, "series": [1.0, 2.0]})
    write(tmp_path, "083004", {"windows": 2, "series": [1.0]})
    assert arm(str(tmp_path)) == [
        "083004/b1_step_placement_summary.json: states 2 windows and files 1 rates, "
        "so the series does not line up with the windows"
    ]


def test_a_document_that_is_not_an_object_is_not_judged(tmp_path):
    gates = tmp_path / "benchmarks" / "results" / "gates" / "082007"
    gates.mkdir(parents=True)
    (gates / "b1_step_placement_summary.json").write_text("[1, 2]", encoding="utf-8")
    assert arm(str(tmp_path)) == []
