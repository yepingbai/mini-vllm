"""Arm 632: a placement run times its step at a probe row it files."""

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
    return checked._a_placement_run_times_its_step_at_a_probe_it_filed_unbound


def _record(tmp_path: Path, payload, run="000001", name="b1_step_placement_unpinned.json"):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / name).write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def _run(index, rows=3):
    return {"step": {"index": index}, "rows": [{"i": i} for i in range(rows)]}


def test_a_step_at_the_first_probe_passes(arm, tmp_path):
    assert arm(_record(tmp_path, _run(0))) == []


def test_a_step_at_the_last_probe_passes(arm, tmp_path):
    assert arm(_record(tmp_path, _run(2))) == []


def test_a_step_past_the_last_probe_is_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, _run(3)))
    assert len(bad) == 1
    assert "times its step at probe 3 but files only 3 probe rows" in bad[0]


def test_a_negative_probe_number_is_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, _run(-1)))
    assert len(bad) == 1
    assert "times its step at probe -1" in bad[0]


def test_a_twenty_row_run_indexed_past_its_end_is_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, _run(20, rows=20)))
    assert len(bad) == 1


def test_two_offending_runs_are_both_reported(arm, tmp_path):
    root = _record(tmp_path, _run(9), run="000001")
    _record(root, _run(9), run="000002")
    assert len(arm(root)) == 2


def test_a_run_without_a_step_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"rows": [{"i": 0}]})) == []


def test_a_step_that_is_not_a_map_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"step": 3, "rows": [{"i": 0}]})) == []


def test_a_step_without_an_index_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"step": {"largest_pct": -1.0}, "rows": [{"i": 0}]})) == []


def test_a_probe_number_that_is_not_a_number_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, _run("2"))) == []


def test_a_probe_number_that_is_a_boolean_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, _run(True))) == []


def test_a_run_without_rows_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"step": {"index": 1}})) == []


def test_a_run_with_no_rows_at_all_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"step": {"index": 0}, "rows": []})) == []


def test_a_run_whose_rows_is_not_a_list_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"step": {"index": 0}, "rows": 3})) == []


def test_a_tree_without_gates_passes(arm, tmp_path):
    assert arm(tmp_path) == []


def test_an_unreadable_file_is_skipped(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates" / "000001"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "b1_step_placement_unpinned.json").write_text("not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_message_names_the_run_it_reads(arm, tmp_path):
    bad = arm(_record(tmp_path, _run(12, rows=12), run="083004"))
    assert len(bad) == 1
    assert bad[0].startswith("083004/b1_step_placement_unpinned.json:")
