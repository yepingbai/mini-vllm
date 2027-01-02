"""A placement summary files the decode rates its run recorded."""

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

ARM = crs._a_placement_summary_repeats_the_rates_its_run_recorded_unbound


def _write_round(root: Path, name: str, summary, run) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    if summary is not None:
        (d / "b1_step_placement_summary.json").write_text(json.dumps(summary))
    if run is not None:
        (d / "b1_step_placement_unpinned.json").write_text(json.dumps(run))


def test_a_summary_that_repeats_its_runs_rates_passes(tmp_path):
    _write_round(tmp_path, "r1", {"series": [15.5, 16.25]}, {"values": [15.5, 16.25]})
    assert ARM(tmp_path) == []


def test_a_summary_whose_rate_drifts_from_its_run_breaks(tmp_path):
    _write_round(tmp_path, "r1", {"series": [15.5, 16.25]}, {"values": [15.5, 17.0]})
    bad = ARM(tmp_path)
    assert bad == ["r1: files 16.25 tok/s at window 1 where its run recorded 17.0"]


def test_a_drift_at_the_first_window_breaks(tmp_path):
    _write_round(tmp_path, "r1", {"series": [1.0, 2.0]}, {"values": [9.0, 2.0]})
    bad = ARM(tmp_path)
    assert bad[0].startswith("r1: files 1.0 tok/s at window 0")


def test_only_the_first_drift_per_round_is_reported(tmp_path):
    _write_round(tmp_path, "r1", {"series": [1.0, 2.0, 3.0]}, {"values": [9.0, 9.0, 9.0]})
    assert len(ARM(tmp_path)) == 1


def test_whole_numbers_and_floats_that_agree_pass(tmp_path):
    _write_round(tmp_path, "r1", {"series": [16, 16.0]}, {"values": [16.0, 16]})
    assert ARM(tmp_path) == []


def test_every_round_is_judged(tmp_path):
    _write_round(tmp_path, "a", {"series": [1.0]}, {"values": [1.0]})
    _write_round(tmp_path, "b", {"series": [1.0]}, {"values": [2.0]})
    _write_round(tmp_path, "c", {"series": [3.0]}, {"values": [4.0]})
    bad = ARM(tmp_path)
    assert len(bad) == 2
    assert bad[0].startswith("b: ")
    assert bad[1].startswith("c: ")


def test_a_series_of_another_length_is_skipped(tmp_path):
    _write_round(tmp_path, "r1", {"series": [1.0, 2.0]}, {"values": [1.0]})
    assert ARM(tmp_path) == []


def test_a_series_without_numbers_is_skipped(tmp_path):
    _write_round(tmp_path, "r1", {"series": ["x"]}, {"values": [1.0]})
    assert ARM(tmp_path) == []


def test_a_boolean_rate_is_skipped(tmp_path):
    _write_round(tmp_path, "r1", {"series": [True]}, {"values": [1.0]})
    assert ARM(tmp_path) == []


def test_a_boolean_run_value_is_skipped(tmp_path):
    _write_round(tmp_path, "r1", {"series": [1.0]}, {"values": [True]})
    assert ARM(tmp_path) == []


def test_a_summary_without_a_series_is_skipped(tmp_path):
    _write_round(tmp_path, "r1", {"windows": 1}, {"values": [1.0]})
    assert ARM(tmp_path) == []


def test_a_run_without_values_is_skipped(tmp_path):
    _write_round(tmp_path, "r1", {"series": [1.0]}, {"windows": 1})
    assert ARM(tmp_path) == []


def test_a_round_without_a_summary_is_skipped(tmp_path):
    _write_round(tmp_path, "r1", None, {"values": [1.0]})
    assert ARM(tmp_path) == []


def test_a_round_without_a_run_is_skipped(tmp_path):
    _write_round(tmp_path, "r1", {"series": [1.0]}, None)
    assert ARM(tmp_path) == []


def test_an_empty_root_passes(tmp_path):
    assert ARM(tmp_path) == []


def test_a_root_without_a_gates_tree_passes(tmp_path):
    (tmp_path / "elsewhere").mkdir()
    assert ARM(tmp_path) == []


def test_the_worktree_passes_the_arm():
    assert ARM(ROOT) == []
