"""Tests for the arm that reads a probe's placement against the affinity it declares."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_placement_probe_places_its_threads_inside_the_affinity_it_declares_unbound as arm,
)


def write(root: Path, name: str, doc) -> Path:
    gates = root / "benchmarks" / "results" / "gates" / name
    gates.mkdir(parents=True, exist_ok=True)
    path = gates / "b1_step_placement_unpinned.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


def run_doc(placements, affinity=None):
    return {
        "affinity": [0, 1, 2, 3] if affinity is None else affinity,
        "rows": [{"i": i, "placement": pl} for i, pl in enumerate(placements)],
    }


def test_missing_gates_directory_is_not_a_break(tmp_path):
    assert arm(str(tmp_path)) == []


def test_a_run_without_an_affinity_is_not_judged(tmp_path):
    write(tmp_path, "082007", {"rows": [{"i": 0, "placement": {"1": 9}}]})
    assert arm(str(tmp_path)) == []


def test_a_run_without_rows_is_not_judged(tmp_path):
    write(tmp_path, "082007", {"affinity": [0, 1]})
    assert arm(str(tmp_path)) == []


def test_an_affinity_that_is_not_a_list_is_not_judged(tmp_path):
    write(tmp_path, "082007", {"affinity": "0,1", "rows": [{"i": 0, "placement": {"1": 9}}]})
    assert arm(str(tmp_path)) == []


def test_an_affinity_holding_a_non_integer_is_not_judged(tmp_path):
    write(tmp_path, "082007", {"affinity": [0, "1"], "rows": [{"i": 0, "placement": {"1": 9}}]})
    assert arm(str(tmp_path)) == []


def test_a_probe_whose_placement_is_not_an_object_is_not_judged(tmp_path):
    write(tmp_path, "082007", {"affinity": [0, 1], "rows": [{"i": 0, "placement": [9]}]})
    assert arm(str(tmp_path)) == []


def test_a_placement_inside_the_affinity_is_clean(tmp_path):
    write(tmp_path, "082007", run_doc([{"1": 0, "2": 3}]))
    assert arm(str(tmp_path)) == []


def test_a_cpu_zero_inside_the_affinity_is_clean(tmp_path):
    write(tmp_path, "082007", run_doc([{"1": 0}]))
    assert arm(str(tmp_path)) == []


def test_a_thread_placed_outside_the_affinity_is_reported(tmp_path):
    write(tmp_path, "082007", run_doc([{"1": 9}]))
    bad = arm(str(tmp_path))
    assert len(bad) == 1
    assert "9" in bad[0] and "outside the affinity" in bad[0]


def test_the_message_names_the_run_directory(tmp_path):
    write(tmp_path, "083004", run_doc([{"1": 7}]))
    assert "083004" in arm(str(tmp_path))[0]


def test_the_message_names_the_probe(tmp_path):
    write(tmp_path, "082007", run_doc([{"1": 0}, {"1": 7}]))
    bad = arm(str(tmp_path))
    assert len(bad) == 1
    assert "probe 1" in bad[0]


def test_two_stray_cpus_in_one_probe_are_one_break(tmp_path):
    write(tmp_path, "082007", run_doc([{"1": 7, "2": 8}]))
    bad = arm(str(tmp_path))
    assert len(bad) == 1
    assert "[7, 8]" in bad[0]


def test_two_probes_outside_are_two_breaks(tmp_path):
    write(tmp_path, "082007", run_doc([{"1": 7}, {"1": 9}]))
    assert len(arm(str(tmp_path))) == 2


def test_a_placement_value_that_is_not_an_integer_is_skipped(tmp_path):
    write(tmp_path, "082007", run_doc([{"1": "7", "2": None, "3": True}]))
    assert arm(str(tmp_path)) == []


def test_only_the_run_that_strays_is_reported(tmp_path):
    write(tmp_path, "082007", run_doc([{"1": 1}]))
    write(tmp_path, "083004", run_doc([{"1": 6}]))
    bad = arm(str(tmp_path))
    assert len(bad) == 1
    assert "083004" in bad[0]


def test_a_probe_with_an_empty_placement_is_clean(tmp_path):
    write(tmp_path, "082007", run_doc([{}]))
    assert arm(str(tmp_path)) == []


def test_the_affinity_of_another_run_does_not_cover_the_probe(tmp_path):
    write(tmp_path, "082007", run_doc([{"1": 5}], affinity=[5]))
    write(tmp_path, "083004", run_doc([{"1": 5}], affinity=[0, 1]))
    bad = arm(str(tmp_path))
    assert len(bad) == 1
    assert "083004" in bad[0]
