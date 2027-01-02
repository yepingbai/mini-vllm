"""Arm 630: a placement run lists each cpu set it summarises once."""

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
    return checked._a_placement_run_lists_each_set_it_summarises_once_unbound


def _record(tmp_path: Path, payload, run="000001", name="b1_step_placement_unpinned.json"):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / name).write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def _run(summary):
    return {"distinct_cpu_sets": summary}


def test_two_different_sets_pass(arm, tmp_path):
    assert arm(_record(tmp_path, _run([[1, 2], [1, 3]]))) == []


def test_a_single_set_passes(arm, tmp_path):
    assert arm(_record(tmp_path, _run([[1, 2]]))) == []


def test_an_empty_summary_passes(arm, tmp_path):
    assert arm(_record(tmp_path, _run([]))) == []


def test_the_same_set_twice_is_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, _run([[1, 2], [1, 2]])))
    assert len(bad) == 1
    assert "files the cpu set [1, 2] more than once" in bad[0]


def test_the_same_set_in_another_order_is_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, _run([[1, 2], [2, 1]])))
    assert len(bad) == 1
    assert "files the cpu set [1, 2] more than once" in bad[0]


def test_a_set_twice_elsewhere_in_the_list_is_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, _run([[1], [2], [3], [2]])))
    assert len(bad) == 1


def test_three_copies_are_reported_twice(arm, tmp_path):
    assert len(arm(_record(tmp_path, _run([[4], [4], [4]])))) == 2


def test_two_offending_runs_are_both_reported(arm, tmp_path):
    root = _record(tmp_path, _run([[1], [1]]), run="000001")
    _record(root, _run([[2], [2]]), run="000002")
    assert len(arm(root)) == 2


def test_a_set_with_one_cpu_repeated_is_still_one_set(arm, tmp_path):
    assert arm(_record(tmp_path, _run([[1, 1], [1]]))) == []


def test_a_run_without_a_summary_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"rows": []})) == []


def test_a_summary_that_is_not_a_list_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"distinct_cpu_sets": 3})) == []


def test_a_group_that_is_not_a_list_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, _run([[1], 2, [3]]))) == []


def test_a_group_with_a_non_integer_cpu_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, _run([[1], ["1"]]))) == []


def test_a_top_level_list_payload_is_skipped(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates" / "000001"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "b1_step_placement_unpinned.json").write_text(
        json.dumps([[1], [1]]), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_tree_without_gates_passes(arm, tmp_path):
    assert arm(tmp_path) == []


def test_an_unreadable_file_is_skipped(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates" / "000001"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "b1_step_placement_unpinned.json").write_text("not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_message_names_the_run_it_reads(arm, tmp_path):
    bad = arm(_record(tmp_path, _run([[7], [7]]), run="083004"))
    assert len(bad) == 1
    assert bad[0].startswith("083004/b1_step_placement_unpinned.json:")
