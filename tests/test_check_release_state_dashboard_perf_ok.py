"""The board's per-cycle perf_ok flag must be the reading it stands over."""

import json
from pathlib import Path

import pytest

from scripts import check_release_state as crs

ROOT = Path(__file__).resolve().parents[1]


def arm(root):
    return crs._dashboard_perf_ok_is_its_own_index_unbound(root)


def board(tmp_path, cycles, **extra):
    path = tmp_path / "benchmarks" / "results" / "dashboard" / "dashboard.json"
    path.parent.mkdir(parents=True)
    payload = {"cycles": cycles}
    payload.update(extra)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def cycle(run_id="R", perf_index=1.1, perf_ok=True):
    return {"run_id": run_id, "perf_index": perf_index, "perf_ok": perf_ok}


def test_a_cleared_index_is_flagged(tmp_path):
    assert arm(board(tmp_path, [cycle("a", 1.2, True)])) == []


def test_a_flag_over_a_below_bar_index_is_a_break(tmp_path):
    bad = arm(board(tmp_path, [cycle("a", 1.01, True)]))
    assert len(bad) == 1 and "'a'" in bad[0] and "1.01" in bad[0]


def test_a_cleared_index_left_unflagged_is_a_break(tmp_path):
    bad = arm(board(tmp_path, [cycle("b", 1.4, False)]))
    assert len(bad) == 1 and "False" in bad[0]


def test_a_flag_over_no_index_is_a_break(tmp_path):
    bad = arm(board(tmp_path, [cycle("c", None, True)]))
    assert len(bad) == 1 and "None" in bad[0]


def test_no_index_and_no_flag_agrees(tmp_path):
    assert arm(board(tmp_path, [cycle("d", None, False)])) == []


def test_the_bar_itself_is_cleared(tmp_path):
    assert arm(board(tmp_path, [cycle("e", 1.03, True)])) == []


def test_a_hair_under_the_bar_is_not_cleared(tmp_path):
    bad = arm(board(tmp_path, [cycle("f", 1.0299, True)]))
    assert len(bad) == 1


def test_a_flag_that_is_not_a_boolean_is_skipped(tmp_path):
    rows = [cycle("g", 1.5, None), cycle("h", 0.9, "yes"), cycle("i", 1.5, 1)]
    assert arm(board(tmp_path, rows)) == []


def test_a_non_numeric_index_is_read_as_an_absence(tmp_path):
    bad = arm(board(tmp_path, [{"run_id": "j", "perf_index": "high", "perf_ok": True}]))
    assert len(bad) == 1 and "None" in bad[0]


def test_an_entries_that_is_not_an_object_is_skipped(tmp_path):
    assert arm(board(tmp_path, [cycle("k", 1.2, True), "nope", 7])) == []


def test_missing_board_is_not_a_claim(tmp_path):
    assert arm(tmp_path) == []


def test_unreadable_board_is_not_a_claim(tmp_path):
    path = tmp_path / "benchmarks" / "results" / "dashboard" / "dashboard.json"
    path.parent.mkdir(parents=True)
    path.write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_board_without_cycles_is_not_a_claim(tmp_path):
    path = tmp_path / "benchmarks" / "results" / "dashboard" / "dashboard.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"cycles": "none"}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_committed_board_agrees_with_itself():
    page = json.loads((ROOT / "benchmarks" / "results" / "dashboard" / "dashboard.json")
                      .read_text(encoding="utf-8"))
    flagged = sum(1 for c in page["cycles"] if c.get("perf_ok") is True)
    assert flagged >= 1
    assert arm(ROOT) == []
