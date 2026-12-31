"""A gate comparison's accuracy counts are the cases it files."""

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

ARM = crs._a_comparison_accuracy_counts_the_cases_it_files_unbound


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    if doc is not None:
        (d / "comparison.json").write_text(json.dumps(doc))


def _case(flag):
    return {"id": "acc-01", "exact": flag}


def _doc(cases, total, exact):
    return {"accuracy": {"cases": cases, "total": total, "exact": exact}}


def test_a_full_pass_passes(tmp_path):
    _write(tmp_path, "r1", _doc([_case(True), _case(True)], 2, 2))
    assert ARM(tmp_path) == []


def test_a_partial_pass_passes(tmp_path):
    _write(tmp_path, "r1", _doc([_case(True), _case(False)], 2, 1))
    assert ARM(tmp_path) == []


def test_a_total_off_the_entry_count_breaks(tmp_path):
    _write(tmp_path, "r1", _doc([_case(True), _case(True)], 3, 2))
    assert ARM(tmp_path) == [
        "r1: its accuracy block declares 3 cases where it files 2 case entries"
    ]


def test_an_exact_count_off_the_marked_entries_breaks(tmp_path):
    _write(tmp_path, "r1", _doc([_case(True), _case(False)], 2, 2))
    assert ARM(tmp_path) == [
        "r1: its accuracy block declares 2 exact cases where 1 of the entries it files are marked exact"
    ]


def test_an_exact_count_below_the_marked_entries_breaks(tmp_path):
    _write(tmp_path, "r1", _doc([_case(True), _case(True)], 2, 1))
    assert len(ARM(tmp_path)) == 1


def test_an_entry_marked_with_a_truthy_string_is_not_counted(tmp_path):
    _write(tmp_path, "r1", _doc([{"id": "a", "exact": "yes"}], 1, 0))
    assert ARM(tmp_path) == []


def test_an_entry_that_is_not_an_object_is_not_counted(tmp_path):
    _write(tmp_path, "r1", _doc([{"id": "a", "exact": True}, "x"], 2, 1))
    assert ARM(tmp_path) == []


def test_an_empty_case_list_with_zero_counts_passes(tmp_path):
    _write(tmp_path, "r1", _doc([], 0, 0))
    assert ARM(tmp_path) == []


def test_a_comparison_without_an_accuracy_block_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"metrics": {}})
    assert ARM(tmp_path) == []


def test_an_accuracy_block_without_a_case_list_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"accuracy": {"total": 3, "exact": 2}})
    assert ARM(tmp_path) == []


def test_a_total_that_is_a_string_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc([_case(True)], "1", 1))
    assert ARM(tmp_path) == []


def test_an_exact_count_that_is_a_string_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc([_case(True)], 1, "1"))
    assert ARM(tmp_path) == []


def test_a_total_that_is_a_bool_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc([_case(True)], True, 1))
    assert ARM(tmp_path) == []


def test_an_accuracy_block_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"accuracy": [1, 2]})
    assert ARM(tmp_path) == []


def test_a_total_break_is_reported_before_an_exact_break(tmp_path):
    _write(tmp_path, "r1", _doc([_case(True)], 5, 5))
    assert "declares 5 cases" in ARM(tmp_path)[0]


def test_each_comparison_is_reported_by_its_directory(tmp_path):
    _write(tmp_path, "r1", _doc([_case(True)], 1, 1))
    _write(tmp_path, "r2", _doc([_case(True)], 2, 1))
    assert ARM(tmp_path) == [
        "r2: its accuracy block declares 2 cases where it files 1 case entries"
    ]


def test_a_tree_without_a_gates_directory_passes(tmp_path):
    assert ARM(tmp_path) == []
