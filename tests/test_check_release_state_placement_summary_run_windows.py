"""A placement summary counts the windows its run probed."""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "check_release_state", ROOT / "scripts" / "check_release_state.py"
)
assert SPEC is not None and SPEC.loader is not None
crs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(crs)

ARM = crs._a_placement_summary_counts_the_windows_its_run_probed_unbound


def _write_round(root: Path, name: str, summary, run) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    if summary is not None:
        (d / "b1_step_placement_summary.json").write_text(json.dumps(summary))
    if run is not None:
        (d / "b1_step_placement_unpinned.json").write_text(json.dumps(run))


def test_a_summary_that_counts_its_runs_windows_passes(tmp_path):
    _write_round(tmp_path, "r1", {"windows": 20}, {"windows": 20})
    assert ARM(tmp_path) == []


def test_a_summary_that_counts_more_windows_than_its_run_breaks(tmp_path):
    _write_round(tmp_path, "r1", {"windows": 21}, {"windows": 20})
    assert ARM(tmp_path) == ["r1: counts 21 windows where its run probed 20"]


def test_a_summary_that_counts_fewer_windows_than_its_run_breaks(tmp_path):
    _write_round(tmp_path, "r1", {"windows": 19}, {"windows": 20})
    assert ARM(tmp_path) == ["r1: counts 19 windows where its run probed 20"]


def test_every_round_is_judged(tmp_path):
    _write_round(tmp_path, "a", {"windows": 20}, {"windows": 20})
    _write_round(tmp_path, "b", {"windows": 20}, {"windows": 12})
    _write_round(tmp_path, "c", {"windows": 30}, {"windows": 12})
    bad = ARM(tmp_path)
    assert len(bad) == 2
    assert bad[0].startswith("b: counts 20")
    assert bad[1].startswith("c: counts 30")


def test_a_zero_against_a_zero_passes(tmp_path):
    _write_round(tmp_path, "r1", {"windows": 0}, {"windows": 0})
    assert ARM(tmp_path) == []


def test_a_boolean_count_is_skipped(tmp_path):
    _write_round(tmp_path, "r1", {"windows": True}, {"windows": 20})
    assert ARM(tmp_path) == []


def test_a_fractional_count_is_skipped(tmp_path):
    _write_round(tmp_path, "r1", {"windows": 20.5}, {"windows": 20})
    assert ARM(tmp_path) == []


def test_a_summary_without_a_count_is_skipped(tmp_path):
    _write_round(tmp_path, "r1", {"series": [1.0]}, {"windows": 20})
    assert ARM(tmp_path) == []


def test_a_run_without_a_count_is_skipped(tmp_path):
    _write_round(tmp_path, "r1", {"windows": 20}, {"values": [1.0]})
    assert ARM(tmp_path) == []


def test_a_run_that_counts_a_boolean_is_skipped(tmp_path):
    _write_round(tmp_path, "r1", {"windows": 1}, {"windows": True})
    assert ARM(tmp_path) == []


def test_a_run_that_counts_a_fraction_is_skipped(tmp_path):
    _write_round(tmp_path, "r1", {"windows": 20}, {"windows": 20.0})
    assert ARM(tmp_path) == []


def test_a_round_without_a_summary_is_skipped(tmp_path):
    _write_round(tmp_path, "r1", None, {"windows": 20})
    assert ARM(tmp_path) == []


def test_a_round_without_a_run_is_skipped(tmp_path):
    _write_round(tmp_path, "r1", {"windows": 20}, None)
    assert ARM(tmp_path) == []


def test_a_summary_that_is_not_an_object_is_skipped(tmp_path):
    _write_round(tmp_path, "r1", [1, 2], {"windows": 20})
    assert ARM(tmp_path) == []


def test_an_empty_root_passes(tmp_path):
    assert ARM(tmp_path) == []


def test_a_root_without_a_gates_tree_passes(tmp_path):
    (tmp_path / "elsewhere").mkdir()
    assert ARM(tmp_path) == []


def test_the_worktree_passes_the_arm():
    assert ARM(ROOT) == []
