"""A placement summary counts the distinct cpu sets its run filed."""

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "check_release_state", ROOT / "scripts" / "check_release_state.py"
)
assert SPEC is not None and SPEC.loader is not None
crs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(crs)

ARM = crs._a_placement_summary_counts_the_sets_its_run_files_unbound


def _write_round(root: Path, name: str, summary, run) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    if summary is not None:
        (d / "b1_step_placement_summary.json").write_text(json.dumps(summary))
    if run is not None:
        (d / "b1_step_placement_unpinned.json").write_text(json.dumps(run))


def test_a_summary_that_counts_its_runs_sets_passes(tmp_path):
    _write_round(
        tmp_path, "r1",
        {"distinct_cpu_sets": 2},
        {"distinct_cpu_sets": ["0-7", "8-15"]},
    )
    assert ARM(tmp_path) == []


def test_a_summary_that_counts_more_sets_than_its_run_files_breaks(tmp_path):
    _write_round(
        tmp_path, "r1",
        {"distinct_cpu_sets": 3},
        {"distinct_cpu_sets": ["0-7", "8-15"]},
    )
    bad = ARM(tmp_path)
    assert bad == ["r1: counts 3 distinct cpu sets where its run files 2"]


def test_a_summary_that_counts_fewer_sets_than_its_run_files_breaks(tmp_path):
    _write_round(
        tmp_path, "r1",
        {"distinct_cpu_sets": 1},
        {"distinct_cpu_sets": ["0-7", "8-15"]},
    )
    assert ARM(tmp_path) == ["r1: counts 1 distinct cpu sets where its run files 2"]


def test_a_count_of_zero_against_an_empty_list_passes(tmp_path):
    _write_round(tmp_path, "r1", {"distinct_cpu_sets": 0}, {"distinct_cpu_sets": []})
    assert ARM(tmp_path) == []


def test_every_round_is_judged(tmp_path):
    _write_round(tmp_path, "a", {"distinct_cpu_sets": 2}, {"distinct_cpu_sets": ["0-7", "8-15"]})
    _write_round(tmp_path, "b", {"distinct_cpu_sets": 2}, {"distinct_cpu_sets": ["0-7"]})
    _write_round(tmp_path, "c", {"distinct_cpu_sets": 1}, {"distinct_cpu_sets": ["0-7", "8-15"]})
    bad = ARM(tmp_path)
    assert len(bad) == 2
    assert bad[0].startswith("b: counts 2")
    assert bad[1].startswith("c: counts 1")


def test_a_summary_with_a_boolean_count_is_skipped(tmp_path):
    _write_round(tmp_path, "r1", {"distinct_cpu_sets": True}, {"distinct_cpu_sets": ["0-7"]})
    assert ARM(tmp_path) == []


def test_a_summary_without_a_count_is_skipped(tmp_path):
    _write_round(tmp_path, "r1", {"windows": 3}, {"distinct_cpu_sets": ["0-7", "8-15"]})
    assert ARM(tmp_path) == []


def test_a_summary_with_a_fractional_count_is_skipped(tmp_path):
    _write_round(tmp_path, "r1", {"distinct_cpu_sets": 2.5}, {"distinct_cpu_sets": ["0-7"]})
    assert ARM(tmp_path) == []


def test_a_run_that_files_a_count_instead_of_a_list_is_skipped(tmp_path):
    _write_round(tmp_path, "r1", {"distinct_cpu_sets": 2}, {"distinct_cpu_sets": 2})
    assert ARM(tmp_path) == []


def test_a_run_without_a_set_list_is_skipped(tmp_path):
    _write_round(tmp_path, "r1", {"distinct_cpu_sets": 2}, {"windows": 3})
    assert ARM(tmp_path) == []


def test_a_round_without_a_summary_is_skipped(tmp_path):
    _write_round(tmp_path, "r1", None, {"distinct_cpu_sets": ["0-7", "8-15"]})
    assert ARM(tmp_path) == []


def test_a_round_without_a_run_is_skipped(tmp_path):
    _write_round(tmp_path, "r1", {"distinct_cpu_sets": 2}, None)
    assert ARM(tmp_path) == []


def test_a_summary_that_is_not_an_object_is_skipped(tmp_path):
    _write_round(tmp_path, "r1", [1, 2, 3], {"distinct_cpu_sets": ["0-7", "8-15"]})
    assert ARM(tmp_path) == []


def test_a_run_that_is_not_an_object_is_skipped(tmp_path):
    _write_round(tmp_path, "r1", {"distinct_cpu_sets": 2}, [1, 2, 3])
    assert ARM(tmp_path) == []


def test_an_empty_root_passes(tmp_path):
    assert ARM(tmp_path) == []


def test_a_root_without_a_gates_tree_passes(tmp_path):
    (tmp_path / "elsewhere").mkdir()
    assert ARM(tmp_path) == []


def test_the_worktree_passes_the_arm():
    assert ARM(ROOT) == []
