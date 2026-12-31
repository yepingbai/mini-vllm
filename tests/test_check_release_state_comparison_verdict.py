"""A gate comparison passes exactly when it files no failure reason."""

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

ARM = crs._a_comparison_verdict_is_the_emptiness_of_the_reasons_it_files_unbound


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    if doc is not None:
        (d / "comparison.json").write_text(json.dumps(doc))


def _doc(passed, reasons):
    return {"passed": passed, "failure_reasons": reasons}


def test_a_pass_with_no_reason_passes(tmp_path):
    _write(tmp_path, "r1", _doc(True, []))
    assert ARM(tmp_path) == []


def test_a_failure_with_a_reason_passes(tmp_path):
    _write(tmp_path, "r1", _doc(False, ["decode_b8_regressed:0.95"]))
    assert ARM(tmp_path) == []


def test_a_failure_with_several_reasons_passes(tmp_path):
    _write(tmp_path, "r1", _doc(False, ["a", "b", "c"]))
    assert ARM(tmp_path) == []


def test_a_pass_with_a_reason_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(True, ["decode_b8_regressed:0.95"]))
    assert ARM(tmp_path) == [
        "r1: files passed=True beside 1 failure reasons, so its verdict is not the reasons it files"
    ]


def test_a_failure_with_no_reason_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(False, []))
    assert ARM(tmp_path) == [
        "r1: files passed=False beside 0 failure reasons, so its verdict is not the reasons it files"
    ]


def test_a_pass_with_two_reasons_names_the_count(tmp_path):
    _write(tmp_path, "r1", _doc(True, ["a", "b"]))
    assert "beside 2 failure reasons" in ARM(tmp_path)[0]


def test_a_comparison_without_a_passed_flag_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"failure_reasons": ["a"]})
    assert ARM(tmp_path) == []


def test_a_comparison_without_reasons_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"passed": False})
    assert ARM(tmp_path) == []


def test_a_passed_flag_that_is_a_string_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"passed": "yes", "failure_reasons": []})
    assert ARM(tmp_path) == []


def test_reasons_that_are_not_a_list_are_skipped(tmp_path):
    _write(tmp_path, "r1", {"passed": False, "failure_reasons": "a"})
    assert ARM(tmp_path) == []


def test_a_passed_flag_of_one_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"passed": 1, "failure_reasons": []})
    assert ARM(tmp_path) == []


def test_each_comparison_is_reported_by_its_directory(tmp_path):
    _write(tmp_path, "r1", _doc(True, []))
    _write(tmp_path, "r2", _doc(False, []))
    assert ARM(tmp_path) == [
        "r2: files passed=False beside 0 failure reasons, so its verdict is not the reasons it files"
    ]


def test_the_first_broken_comparison_in_order_is_reported(tmp_path):
    _write(tmp_path, "b", _doc(True, ["x"]))
    _write(tmp_path, "a", _doc(False, []))
    assert [m.split(":")[0] for m in ARM(tmp_path)] == ["a", "b"]


def test_a_gates_directory_with_other_files_is_read(tmp_path):
    d = tmp_path / "benchmarks" / "results" / "gates" / "r1"
    d.mkdir(parents=True)
    (d / "comparison.json").write_text(json.dumps(_doc(True, ["x"])))
    (d / "no_gate.json").write_text(json.dumps({"passed": False}))
    assert len(ARM(tmp_path)) == 1


def test_a_directory_without_a_comparison_is_skipped(tmp_path):
    d = tmp_path / "benchmarks" / "results" / "gates" / "r1"
    d.mkdir(parents=True)
    (d / "no_gate.json").write_text(json.dumps(_doc(True, ["x"])))
    assert ARM(tmp_path) == []


def test_a_comparison_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", ["not", "a", "doc"])
    assert ARM(tmp_path) == []


def test_a_tree_without_a_gates_directory_passes(tmp_path):
    assert ARM(tmp_path) == []
