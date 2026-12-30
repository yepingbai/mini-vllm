"""Arm 622: a placement run lists exactly the probes that moved threads."""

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
    return checked._a_placement_run_lists_exactly_the_probes_that_moved_unbound


def _record(tmp_path: Path, payload, run="000001", name="b1_step_placement_unpinned.json"):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / name).write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def _run(rows, changes):
    return {"rows": rows, "placement_changes_at": changes}


def _row(index, moved):
    return {"i": index, "n_threads_moved_since_last": moved, "placement": {"t0": 3}}


def test_a_run_that_lists_every_mover_passes(arm, tmp_path):
    doc = _run([_row(0, 0), _row(1, 2), _row(2, 0)], [1])
    assert arm(_record(tmp_path, doc)) == []


def test_a_run_with_no_changes_and_no_movement_passes(arm, tmp_path):
    doc = _run([_row(0, 0), _row(1, 0)], [])
    assert arm(_record(tmp_path, doc)) == []


def test_a_listed_probe_that_reports_no_movement_is_reported(arm, tmp_path):
    doc = _run([_row(0, 0), _row(1, 0)], [1])
    bad = arm(_record(tmp_path, doc))
    assert len(bad) == 1
    assert "lists 1 placement changes" in bad[0]


def test_an_unlisted_probe_that_reports_movement_is_reported(arm, tmp_path):
    doc = _run([_row(0, 0), _row(1, 3)], [])
    bad = arm(_record(tmp_path, doc))
    assert len(bad) == 1
    assert "1 probes report moved threads" in bad[0]


def test_positions_out_of_order_still_agree(arm, tmp_path):
    doc = _run([_row(0, 1), _row(2, 2)], [2, 0])
    assert arm(_record(tmp_path, doc)) == []


def test_two_disagreeing_runs_are_both_reported(arm, tmp_path):
    root = _record(tmp_path, _run([_row(0, 0)], [0]), run="000001")
    _record(root, _run([_row(0, 0)], [0]), run="000002")
    assert len(arm(root)) == 2


def test_an_empty_change_list_beside_a_mover_is_reported(arm, tmp_path):
    doc = _run([_row(5, 1)], [])
    assert len(arm(_record(tmp_path, doc))) == 1


def test_a_row_without_the_movement_field_is_skipped(arm, tmp_path):
    doc = {"rows": [{"i": 0, "placement": {"t0": 3}}], "placement_changes_at": []}
    assert arm(_record(tmp_path, doc)) == []


def test_a_row_without_a_number_is_skipped(arm, tmp_path):
    doc = {"rows": [{"i": None, "n_threads_moved_since_last": 3}], "placement_changes_at": []}
    assert arm(_record(tmp_path, doc)) == []


def test_a_boolean_change_number_is_ignored(arm, tmp_path):
    doc = _run([_row(0, 0)], [True])
    assert arm(_record(tmp_path, doc)) == []


def test_a_boolean_movement_reading_is_ignored(arm, tmp_path):
    doc = _run([{"i": 0, "n_threads_moved_since_last": True}], [])
    assert arm(_record(tmp_path, doc)) == []


def test_a_file_without_rows_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"placement_changes_at": [0]})) == []


def test_a_file_without_a_change_list_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"rows": [_row(0, 1)]})) == []


def test_a_top_level_list_payload_is_skipped(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates" / "000001"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "b1_step_placement_unpinned.json").write_text(
        json.dumps([_run([_row(0, 1)], [])]), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_tree_without_gates_passes(arm, tmp_path):
    assert arm(tmp_path) == []


def test_an_unreadable_file_is_skipped(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates" / "000001"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "b1_step_placement_unpinned.json").write_text("not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_message_names_the_run_and_both_counts(arm, tmp_path):
    doc = _run([_row(0, 0), _row(1, 2)], [1, 2])
    bad = arm(_record(tmp_path, doc))
    assert len(bad) == 1
    assert bad[0].startswith("000001/b1_step_placement_unpinned.json: the run lists 2 placement changes [1, 2]")
    assert bad[0].endswith("but 1 probes report moved threads [1]")
