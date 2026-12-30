"""Arm 625: a placement run places only cpus inside the affinity it declares."""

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
    return checked._a_placement_run_places_cpus_it_declares_unbound


def _record(tmp_path: Path, payload, run="000001", name="b1_step_placement_unpinned.json"):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / name).write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def _row(cpus, placed):
    return {"i": 0, "distinct_cpus": cpus, "placement": {"t0": placed}}


def _run(affinity, rows):
    return {"affinity": affinity, "rows": rows}


def test_cpus_inside_the_affinity_pass(arm, tmp_path):
    assert arm(_record(tmp_path, _run([0, 1, 2], [_row([0, 2], 1)]))) == []


def test_a_cpu_outside_the_affinity_in_the_distinct_list_is_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, _run([0, 1], [_row([0, 5], 1)])))
    assert len(bad) == 1
    assert "name 1 outside it: [5]" in bad[0]


def test_a_cpu_outside_the_affinity_in_the_placement_is_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, _run([0, 1], [_row([0], 7)])))
    assert len(bad) == 1
    assert "outside it: [7]" in bad[0]


def test_a_run_that_names_no_cpu_passes(arm, tmp_path):
    assert arm(_record(tmp_path, _run([0, 1], []))) == []


def test_an_affinity_that_is_not_a_list_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"affinity": 32, "rows": [_row([9], 9)]})) == []


def test_a_run_without_rows_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"affinity": [0]})) == []


def test_a_non_integer_affinity_entry_is_ignored(arm, tmp_path):
    assert arm(_record(tmp_path, _run([0, 1, "x"], [_row([1], 0)]))) == []


def test_a_non_integer_cpu_is_ignored(arm, tmp_path):
    assert arm(_record(tmp_path, _run([0], [_row([0, "y"], 0)]))) == []


def test_two_offending_runs_are_both_reported(arm, tmp_path):
    root = _record(tmp_path, _run([0], [_row([9], 0)]), run="000001")
    _record(root, _run([0], [_row([9], 0)]), run="000002")
    assert len(arm(root)) == 2


def test_both_readings_outside_the_affinity_are_one_break(arm, tmp_path):
    bad = arm(_record(tmp_path, _run([0], [_row([8], 9)])))
    assert len(bad) == 1
    assert "name 2 outside it: [8, 9]" in bad[0]


def test_a_top_level_list_payload_is_skipped(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates" / "000001"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "b1_step_placement_unpinned.json").write_text(
        json.dumps([_run([0], [_row([9], 0)])]), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_tree_without_gates_passes(arm, tmp_path):
    assert arm(tmp_path) == []


def test_an_unreadable_file_is_skipped(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates" / "000001"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "b1_step_placement_unpinned.json").write_text("not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_boolean_cpu_is_ignored(arm, tmp_path):
    row = {"i": 0, "distinct_cpus": [0], "placement": {"t0": True}}
    assert arm(_record(tmp_path, _run([0], [row]))) == []


def test_an_empty_affinity_beside_named_cpus_is_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, _run([], [_row([3], 3)])))
    assert len(bad) == 1
    assert "declares 0 cpus of affinity" in bad[0]


def test_a_cpu_named_twice_is_listed_once(arm, tmp_path):
    bad = arm(_record(tmp_path, _run([0], [_row([9, 9], 9)])))
    assert len(bad) == 1
    assert bad[0].endswith("[9]")


def test_the_message_names_the_run_it_reads(arm, tmp_path):
    bad = arm(_record(tmp_path, _run([0], [_row([9], 0)]), run="083004"))
    assert len(bad) == 1
    assert bad[0].startswith("083004/b1_step_placement_unpinned.json:")
