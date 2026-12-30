"""Arm 631: a placement run names each cpu of the affinity it declares once."""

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
    return checked._a_placement_run_names_each_affinity_cpu_once_unbound


def _record(tmp_path: Path, payload, run="000001", name="b1_step_placement_unpinned.json"):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / name).write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def _run(affinity):
    return {"affinity": affinity}


def test_a_run_naming_each_cpu_once_passes(arm, tmp_path):
    assert arm(_record(tmp_path, _run([0, 1, 2]))) == []


def test_a_single_cpu_affinity_passes(arm, tmp_path):
    assert arm(_record(tmp_path, _run([7]))) == []


def test_cpus_in_any_order_pass(arm, tmp_path):
    assert arm(_record(tmp_path, _run([2, 0, 1]))) == []


def test_a_repeated_cpu_is_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, _run([0, 1, 1])))
    assert len(bad) == 1
    assert "names the cpu 1 more than once over 3 entries" in bad[0]


def test_a_cpu_repeated_later_in_the_list_is_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, _run([5, 1, 2, 5])))
    assert len(bad) == 1
    assert "names the cpu 5 more than once over 4 entries" in bad[0]


def test_one_report_per_run_however_many_repeats(arm, tmp_path):
    assert len(arm(_record(tmp_path, _run([1, 1, 2, 2, 3, 3])))) == 1


def test_two_offending_runs_are_both_reported(arm, tmp_path):
    root = _record(tmp_path, _run([0, 0]), run="000001")
    _record(root, _run([1, 1]), run="000002")
    assert len(arm(root)) == 2


def test_a_dense_affinity_of_thirty_two_cpus_passes(arm, tmp_path):
    assert arm(_record(tmp_path, _run(list(range(32))))) == []


def test_a_run_without_an_affinity_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"rows": []})) == []


def test_an_empty_affinity_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, _run([]))) == []


def test_an_affinity_that_is_not_a_list_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, _run(32))) == []


def test_an_affinity_with_a_non_integer_cpu_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, _run([0, "1", 1]))) == []


def test_a_top_level_list_payload_is_skipped(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates" / "000001"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "b1_step_placement_unpinned.json").write_text(
        json.dumps([_run([1, 1])]), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_tree_without_gates_passes(arm, tmp_path):
    assert arm(tmp_path) == []


def test_an_unreadable_file_is_skipped(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates" / "000001"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "b1_step_placement_unpinned.json").write_text("not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_second_run_naming_each_cpu_once_is_silent(arm, tmp_path):
    root = _record(tmp_path, _run([0, 1]), run="000001")
    _record(root, _run([4, 9, 11]), run="000002")
    assert arm(root) == []


def test_the_message_names_the_run_it_reads(arm, tmp_path):
    bad = arm(_record(tmp_path, _run([9, 9]), run="083004"))
    assert len(bad) == 1
    assert bad[0].startswith("083004/b1_step_placement_unpinned.json:")
