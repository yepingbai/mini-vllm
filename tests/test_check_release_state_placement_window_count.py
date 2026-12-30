"""Arm 626: a placement run files as many probe rows as windows it declares."""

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
    return checked._a_placement_run_files_a_row_per_window_unbound


def _record(tmp_path: Path, payload, run="000001", name="b1_step_placement_unpinned.json"):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / name).write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def _row(index):
    return {"i": index, "distinct_cpus": [1], "placement": {"t0": 1}}


def _run(windows, count):
    return {"windows": windows, "rows": [_row(i) for i in range(count)]}


def test_a_run_with_a_row_per_window_passes(arm, tmp_path):
    assert arm(_record(tmp_path, _run(2, 2))) == []


def test_a_run_with_no_windows_and_no_rows_passes(arm, tmp_path):
    assert arm(_record(tmp_path, _run(0, 0))) == []


def test_a_run_declaring_more_windows_than_rows_is_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, _run(3, 2)))
    assert len(bad) == 1
    assert "declares 3 windows but files 2 probe rows" in bad[0]


def test_a_run_filing_more_rows_than_windows_is_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, _run(1, 2)))
    assert len(bad) == 1
    assert "declares 1 windows but files 2 probe rows" in bad[0]


def test_two_offending_runs_are_both_reported(arm, tmp_path):
    root = _record(tmp_path, _run(5, 1), run="000001")
    _record(root, _run(5, 1), run="000002")
    assert len(arm(root)) == 2


def test_a_window_count_that_is_not_a_number_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"windows": "20", "rows": [_row(0)]})) == []


def test_a_window_count_that_is_a_boolean_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"windows": True, "rows": [_row(0)]})) == []


def test_a_run_without_rows_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"windows": 4})) == []


def test_a_run_whose_rows_is_not_a_list_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"windows": 4, "rows": 4})) == []


def test_a_file_without_a_window_count_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"rows": [_row(0)]})) == []


def test_a_top_level_list_payload_is_skipped(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates" / "000001"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "b1_step_placement_unpinned.json").write_text(
        json.dumps([_run(2, 0)]), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_tree_without_gates_passes(arm, tmp_path):
    assert arm(tmp_path) == []


def test_an_unreadable_file_is_skipped(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates" / "000001"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "b1_step_placement_unpinned.json").write_text("not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_mismatch_of_one_is_reported(arm, tmp_path):
    assert len(arm(_record(tmp_path, _run(2, 1)))) == 1


def test_a_run_with_twelve_windows_passes(arm, tmp_path):
    assert arm(_record(tmp_path, _run(12, 12))) == []


def test_two_agreeing_runs_are_both_silent(arm, tmp_path):
    root = _record(tmp_path, _run(2, 2), run="000001")
    _record(root, _run(12, 12), run="000002")
    assert arm(root) == []


def test_the_message_names_the_run_it_reads(arm, tmp_path):
    bad = arm(_record(tmp_path, _run(9, 1), run="083004"))
    assert len(bad) == 1
    assert bad[0].startswith("083004/b1_step_placement_unpinned.json:")
