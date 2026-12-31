"""A gate comparison's accuracy block passes exactly when every case matched."""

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

ARM = crs._a_comparison_accuracy_passes_when_every_case_matched_unbound


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    if doc is not None:
        (d / "comparison.json").write_text(json.dumps(doc))


def _doc(total, exact, passed):
    return {"accuracy": {"total": total, "exact": exact, "passed": passed}}


def test_a_full_match_that_passes_passes(tmp_path):
    _write(tmp_path, "r1", _doc(12, 12, True))
    assert ARM(tmp_path) == []


def test_a_partial_match_that_fails_passes(tmp_path):
    _write(tmp_path, "r1", _doc(12, 11, False))
    assert ARM(tmp_path) == []


def test_a_zero_case_run_that_passes_passes(tmp_path):
    _write(tmp_path, "r1", _doc(0, 0, True))
    assert ARM(tmp_path) == []


def test_a_partial_match_that_passes_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(12, 11, True))
    assert ARM(tmp_path) == [
        "r1: its accuracy block files passed=True beside 11 exact of 12 cases"
    ]


def test_a_full_match_that_fails_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(12, 12, False))
    assert ARM(tmp_path) == [
        "r1: its accuracy block files passed=False beside 12 exact of 12 cases"
    ]


def test_an_exact_count_above_the_total_that_passes_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(11, 12, True))
    assert len(ARM(tmp_path)) == 1


def test_an_exact_count_above_the_total_that_fails_passes(tmp_path):
    _write(tmp_path, "r1", _doc(11, 12, False))
    assert ARM(tmp_path) == []


def test_a_comparison_without_an_accuracy_block_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"metrics": {}})
    assert ARM(tmp_path) == []


def test_a_block_without_a_total_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"accuracy": {"exact": 1, "passed": True}})
    assert ARM(tmp_path) == []


def test_a_block_without_an_exact_count_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"accuracy": {"total": 1, "passed": True}})
    assert ARM(tmp_path) == []


def test_a_block_without_a_passed_flag_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"accuracy": {"total": 1, "exact": 0}})
    assert ARM(tmp_path) == []


def test_a_passed_flag_that_is_a_string_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"accuracy": {"total": 1, "exact": 0, "passed": "no"}})
    assert ARM(tmp_path) == []


def test_a_total_that_is_a_bool_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"accuracy": {"total": True, "exact": 0, "passed": False}})
    assert ARM(tmp_path) == []


def test_an_accuracy_block_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"accuracy": "pass"})
    assert ARM(tmp_path) == []


def test_each_comparison_is_reported_by_its_directory(tmp_path):
    _write(tmp_path, "r1", _doc(12, 12, True))
    _write(tmp_path, "r2", _doc(12, 10, True))
    assert ARM(tmp_path) == [
        "r2: its accuracy block files passed=True beside 10 exact of 12 cases"
    ]


def test_a_directory_without_a_comparison_is_skipped(tmp_path):
    d = tmp_path / "benchmarks" / "results" / "gates" / "r1"
    d.mkdir(parents=True)
    (d / "no_gate.json").write_text(json.dumps(_doc(12, 10, True)))
    assert ARM(tmp_path) == []


def test_a_tree_without_a_gates_directory_passes(tmp_path):
    assert ARM(tmp_path) == []
