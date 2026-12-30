"""Arm 624: a placement run summarises only cpu sets its probes observed."""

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
    return checked._a_placement_run_summarises_sets_its_probes_observed_unbound


def _record(tmp_path: Path, payload, run="000001", name="b1_step_placement_unpinned.json"):
    gate = tmp_path / "benchmarks/results/gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / name).write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def _row(index, cpus):
    return {"i": index, "distinct_cpus": cpus, "placement": {"t0": 3}}


def _run(rows, sets):
    return {"rows": rows, "distinct_cpu_sets": sets}


def test_a_set_a_probe_observed_passes(arm, tmp_path):
    assert arm(_record(tmp_path, _run([_row(0, [1, 3, 5])], [[1, 3, 5]]))) == []


def test_a_run_that_summarises_nothing_passes(arm, tmp_path):
    assert arm(_record(tmp_path, _run([_row(0, [1, 3])], []))) == []


def test_a_set_no_probe_observed_is_reported(arm, tmp_path):
    bad = arm(_record(tmp_path, _run([_row(0, [1, 3, 5])], [[1, 3]])))
    assert len(bad) == 1
    assert "is not one of the 1 probe readings" in bad[0]


def test_the_elements_order_does_not_matter(arm, tmp_path):
    assert arm(_record(tmp_path, _run([_row(0, [3, 1, 5])], [[1, 3, 5]]))) == []


def test_two_offending_sets_in_one_run_are_one_break(arm, tmp_path):
    bad = arm(_record(tmp_path, _run([_row(0, [1, 3])], [[1, 3], [7], [9]])))
    assert len(bad) == 1
    assert "the run summarises 3 cpu sets but [7] is not" in bad[0]


def test_two_offending_runs_are_both_reported(arm, tmp_path):
    root = _record(tmp_path, _run([_row(0, [1])], [[2]]), run="000001")
    _record(root, _run([_row(0, [1])], [[2]]), run="000002")
    assert len(arm(root)) == 2


def test_a_summary_that_is_not_a_list_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"rows": [_row(0, [1])], "distinct_cpu_sets": "nope"})) == []


def test_a_run_without_rows_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, {"distinct_cpu_sets": [[1]]})) == []


def test_a_run_whose_rows_file_no_cpu_list_is_skipped(arm, tmp_path):
    doc = {"rows": [{"i": 0, "placement": {"t0": 3}}], "distinct_cpu_sets": [[1]]}
    assert arm(_record(tmp_path, doc)) == []


def test_a_listed_entry_that_is_not_a_list_is_skipped(arm, tmp_path):
    assert arm(_record(tmp_path, _run([_row(0, [1])], [1]))) == []


def test_a_top_level_list_payload_is_skipped(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates" / "000001"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "b1_step_placement_unpinned.json").write_text(
        json.dumps([_run([_row(0, [1])], [[2]])]), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_tree_without_gates_passes(arm, tmp_path):
    assert arm(tmp_path) == []


def test_an_unreadable_file_is_skipped(arm, tmp_path):
    gate = tmp_path / "benchmarks/results/gates" / "000001"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "b1_step_placement_unpinned.json").write_text("not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_summarised_set_repeated_twice_still_agrees(arm, tmp_path):
    assert arm(_record(tmp_path, _run([_row(0, [1, 3])], [[1, 3], [3, 1]]))) == []


def test_a_set_with_repeated_cpus_is_matched_as_filed(arm, tmp_path):
    assert arm(_record(tmp_path, _run([_row(0, [1, 1, 3])], [[1, 1, 3]]))) == []


def test_a_strict_subset_of_an_observed_set_is_reported(arm, tmp_path):
    assert len(arm(_record(tmp_path, _run([_row(0, [1, 3, 5])], [[1, 3]])))) == 1


def test_the_message_names_the_run_it_reads(arm, tmp_path):
    bad = arm(_record(tmp_path, _run([_row(0, [1])], [[2]]), run="083004"))
    assert len(bad) == 1
    assert bad[0].startswith("083004/b1_step_placement_unpinned.json:")
