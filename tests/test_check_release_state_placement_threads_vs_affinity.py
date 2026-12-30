"""Tests for the arm that reads a probe's threads against the affinity it declares."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_placement_probe_sees_no_more_threads_than_its_affinity_holds_unbound as arm,
)


def write(root: Path, name: str, doc) -> Path:
    gates = root / "benchmarks" / "results" / "gates" / name
    gates.mkdir(parents=True, exist_ok=True)
    path = gates / "b1_step_placement_unpinned.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


def run_doc(seen, affinity=(0, 1, 2, 3)):
    return {
        "affinity": list(affinity),
        "rows": [{"i": i, "threads_seen": value} for i, value in enumerate(seen)],
    }


def test_missing_gates_directory_is_not_a_break(tmp_path):
    assert arm(str(tmp_path)) == []


def test_a_run_without_an_affinity_is_not_judged(tmp_path):
    write(tmp_path, "082007", {"rows": [{"i": 0, "threads_seen": 99}]})
    assert arm(str(tmp_path)) == []


def test_a_run_without_rows_is_not_judged(tmp_path):
    write(tmp_path, "082007", {"affinity": [0, 1]})
    assert arm(str(tmp_path)) == []


def test_an_affinity_that_is_not_a_list_is_not_judged(tmp_path):
    write(tmp_path, "082007", {"affinity": "0,1", "rows": [{"i": 0, "threads_seen": 9}]})
    assert arm(str(tmp_path)) == []


def test_an_affinity_holding_a_non_integer_is_not_judged(tmp_path):
    write(tmp_path, "082007", {"affinity": [0, "1"], "rows": [{"i": 0, "threads_seen": 9}]})
    assert arm(str(tmp_path)) == []


def test_a_probe_at_the_affinity_bound_is_clean(tmp_path):
    write(tmp_path, "082007", run_doc([4]))
    assert arm(str(tmp_path)) == []


def test_a_probe_below_the_bound_is_clean(tmp_path):
    write(tmp_path, "082007", run_doc([1, 2, 3]))
    assert arm(str(tmp_path)) == []


def test_a_probe_above_the_bound_is_reported(tmp_path):
    write(tmp_path, "082007", run_doc([5]))
    bad = arm(str(tmp_path))
    assert len(bad) == 1
    assert "5 threads" in bad[0] and "holds 4 cpus" in bad[0]


def test_the_message_names_the_run_directory(tmp_path):
    write(tmp_path, "083004", run_doc([9]))
    assert "083004" in arm(str(tmp_path))[0]


def test_the_message_names_the_probe(tmp_path):
    write(tmp_path, "082007", run_doc([1, 7]))
    bad = arm(str(tmp_path))
    assert len(bad) == 1
    assert "probe 1" in bad[0]


def test_two_probes_above_the_bound_are_two_breaks(tmp_path):
    write(tmp_path, "082007", run_doc([5, 6]))
    assert len(arm(str(tmp_path))) == 2


def test_a_probe_without_a_thread_count_is_not_judged(tmp_path):
    write(tmp_path, "082007", {"affinity": [0, 1], "rows": [{"i": 0}, {"i": 1, "threads_seen": None}]})
    assert arm(str(tmp_path)) == []


def test_a_probe_whose_thread_count_is_not_a_whole_number_is_not_judged(tmp_path):
    write(tmp_path, "082007", {"affinity": [0, 1], "rows": [{"i": 0, "threads_seen": "9"}, {"i": 1, "threads_seen": 9.5}]})
    assert arm(str(tmp_path)) == []


def test_a_probe_whose_thread_count_is_a_boolean_is_not_judged(tmp_path):
    write(tmp_path, "082007", {"affinity": [0], "rows": [{"i": 0, "threads_seen": True}]})
    assert arm(str(tmp_path)) == []


def test_a_row_that_is_not_an_object_is_skipped(tmp_path):
    write(tmp_path, "082007", {"affinity": [0, 1], "rows": [None, {"i": 1, "threads_seen": 3}]})
    bad = arm(str(tmp_path))
    assert len(bad) == 1


def test_a_repeated_cpu_in_the_affinity_narrows_the_bound(tmp_path):
    write(tmp_path, "082007", run_doc([3], affinity=(0, 0, 1)))
    assert len(arm(str(tmp_path))) == 1


def test_only_the_run_that_overshoots_is_reported(tmp_path):
    write(tmp_path, "082007", run_doc([2]))
    write(tmp_path, "083004", run_doc([9]))
    bad = arm(str(tmp_path))
    assert len(bad) == 1
    assert "083004" in bad[0]
