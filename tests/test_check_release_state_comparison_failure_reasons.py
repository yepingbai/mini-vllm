"""A gate comparison's failure reasons are distinct and say something."""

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

ARM = crs._a_comparison_failure_reasons_are_unique_unbound


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    (d / "comparison.json").write_text(json.dumps(doc))


def _doc(reasons):
    return {"failure_reasons": reasons}


def test_distinct_reasons_pass(tmp_path):
    _write(tmp_path, "r1", _doc(["floors", "spread"]))
    assert ARM(tmp_path) == []


def test_an_empty_list_passes(tmp_path):
    _write(tmp_path, "r1", _doc([]))
    assert ARM(tmp_path) == []


def test_one_reason_passes(tmp_path):
    _write(tmp_path, "r1", _doc(["floors"]))
    assert ARM(tmp_path) == []


def test_a_repeated_reason_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(["floors", "floors"]))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json gives the failure reason 'floors' twice"
    ]


def test_a_blank_reason_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(["floors", "   "]))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json gives a failure reason that says nothing"
    ]


def test_an_empty_string_breaks(tmp_path):
    _write(tmp_path, "r1", _doc([""]))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json gives a failure reason that says nothing"
    ]


def test_both_defects_are_reported(tmp_path):
    _write(tmp_path, "r1", _doc(["", "floors", "floors"]))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json gives a failure reason that says nothing",
        "gates/r1/comparison.json gives the failure reason 'floors' twice",
    ]


def test_a_missing_list_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"passed": False})
    assert ARM(tmp_path) == []


def test_a_value_that_is_not_a_list_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc("floors"))
    assert ARM(tmp_path) == []


def test_a_non_string_entry_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc([3, 3]))
    assert ARM(tmp_path) == []


def test_a_comparison_that_is_not_an_object_is_skipped(tmp_path):
    d = tmp_path / "benchmarks" / "results" / "gates" / "r1"
    d.mkdir(parents=True)
    (d / "comparison.json").write_text("[]")
    assert ARM(tmp_path) == []


def test_two_runs_report_their_own_reasons(tmp_path):
    _write(tmp_path, "r1", _doc(["floors", "floors"]))
    _write(tmp_path, "r2", _doc(["spread"]))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json gives the failure reason 'floors' twice"
    ]


def test_reasons_that_differ_in_case_are_distinct(tmp_path):
    _write(tmp_path, "r1", _doc(["Floors", "floors"]))
    assert ARM(tmp_path) == []


def test_surrounding_spaces_do_not_make_a_reason_blank(tmp_path):
    _write(tmp_path, "r1", _doc([" floors "]))
    assert ARM(tmp_path) == []


def test_a_missing_gates_directory_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_three_distinct_reasons_pass(tmp_path):
    _write(tmp_path, "r1", _doc(["a", "b", "c"]))
    assert ARM(tmp_path) == []


def test_a_reason_repeated_three_times_is_reported_twice(tmp_path):
    _write(tmp_path, "r1", _doc(["x", "x", "x"]))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json gives the failure reason 'x' twice",
        "gates/r1/comparison.json gives the failure reason 'x' twice",
    ]
