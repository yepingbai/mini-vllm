"""A gate comparison's environment snapshots are readings."""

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

ARM = crs._a_comparison_environment_snapshot_is_a_reading_unbound

THREE = [1.0, 2.0, 3.0]


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    (d / "comparison.json").write_text(json.dumps(doc))


def _doc(start=THREE, end=THREE, **extra):
    prov = dict(extra)
    if start is not None:
        prov["env_start"] = start
    if end is not None:
        prov["env_end"] = end
    return {"provenance": prov}


def test_two_three_window_snapshots_pass(tmp_path):
    _write(tmp_path, "r1", _doc())
    assert ARM(tmp_path) == []


def test_zero_loads_pass(tmp_path):
    _write(tmp_path, "r1", _doc([0.0, 0.0, 0.0], [0, 0, 0]))
    assert ARM(tmp_path) == []


def test_only_a_start_snapshot_passes(tmp_path):
    _write(tmp_path, "r1", _doc(end=None))
    assert ARM(tmp_path) == []


def test_only_an_end_snapshot_passes(tmp_path):
    _write(tmp_path, "r1", _doc(start=None))
    assert ARM(tmp_path) == []


def test_a_short_start_snapshot_breaks(tmp_path):
    _write(tmp_path, "r1", _doc([1.0, 2.0], THREE))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json files env_start with 2 window(s) instead of three"
    ]


def test_a_short_end_snapshot_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(THREE, [1.0]))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json files env_end with 1 window(s) instead of three"
    ]


def test_a_negative_start_load_breaks(tmp_path):
    _write(tmp_path, "r1", _doc([1.0, -0.5, 3.0]))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json files env_start window 1 as -0.5, "
        "which is a negative load"
    ]


def test_a_negative_end_load_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(THREE, [1.0, 2.0, -3]))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json files env_end window 2 as -3, "
        "which is a negative load"
    ]


def test_a_string_window_breaks(tmp_path):
    _write(tmp_path, "r1", _doc([1.0, "2.0", 3.0]))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json files env_start window 1 as '2.0', "
        "which is not a number"
    ]


def test_a_boolean_window_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(THREE, [1.0, True, 3.0]))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json files env_end window 1 as True, "
        "which is not a number"
    ]


def test_a_null_window_breaks(tmp_path):
    _write(tmp_path, "r1", _doc([1.0, None, 3.0]))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json files env_start window 1 as None, "
        "which is not a number"
    ]


def test_an_infinite_window_breaks(tmp_path):
    doc = _doc(THREE)
    doc["provenance"]["env_start"] = [1.0, float("inf"), 3.0]
    _write(tmp_path, "r1", doc)
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json files env_start window 1 as inf, "
        "which is not a finite reading"
    ]


def test_a_nan_window_breaks(tmp_path):
    doc = _doc(THREE)
    doc["provenance"]["env_end"] = [1.0, float("nan"), 3.0]
    _write(tmp_path, "r1", doc)
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json files env_end window 1 as nan, "
        "which is not a finite reading"
    ]


def test_snapshots_that_are_not_lists_are_skipped(tmp_path):
    _write(tmp_path, "r1", _doc("1.0 2.0 3.0", {"a": 1}))
    assert ARM(tmp_path) == []


def test_a_missing_provenance_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": {}})
    assert ARM(tmp_path) == []


def test_a_comparison_that_is_not_an_object_is_skipped(tmp_path):
    d = tmp_path / "benchmarks" / "results" / "gates" / "r1"
    d.mkdir(parents=True)
    (d / "comparison.json").write_text("[]")
    assert ARM(tmp_path) == []


def test_a_missing_gates_directory_is_silent(tmp_path):
    assert ARM(tmp_path) == []
