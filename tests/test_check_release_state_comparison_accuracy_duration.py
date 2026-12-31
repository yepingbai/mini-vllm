"""A gate comparison's accuracy block files a positive sweep duration."""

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

ARM = crs._a_comparison_accuracy_files_a_positive_sweep_duration_unbound


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    (d / "comparison.json").write_text(json.dumps(doc))


def _doc(sweep):
    return {"accuracy": {"duration_s": sweep}}


def _message(name, sweep):
    return (
        f"{name}: its accuracy block files a sweep of {sweep!r}s, "
        f"which is not a positive number of seconds"
    )


def test_a_positive_duration_passes(tmp_path):
    _write(tmp_path, "r1", _doc(193.07))
    assert ARM(tmp_path) == []


def test_a_whole_number_of_seconds_passes(tmp_path):
    _write(tmp_path, "r1", _doc(12))
    assert ARM(tmp_path) == []


def test_a_zero_duration_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(0))
    assert ARM(tmp_path) == [_message("r1", 0)]


def test_a_negative_duration_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(-1.5))
    assert ARM(tmp_path) == [_message("r1", -1.5)]


def test_a_zero_float_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(0.0))
    assert ARM(tmp_path) == [_message("r1", 0.0)]


def test_a_duration_without_the_field_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"accuracy": {}})
    assert ARM(tmp_path) == []


def test_a_null_duration_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc(None))
    assert ARM(tmp_path) == []


def test_a_duration_that_is_a_string_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc("193.07"))
    assert ARM(tmp_path) == []


def test_a_duration_that_is_a_flag_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc(True))
    assert ARM(tmp_path) == []


def test_an_accuracy_block_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"accuracy": "ok"})
    assert ARM(tmp_path) == []


def test_a_comparison_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", ["x"])
    assert ARM(tmp_path) == []


def test_a_very_small_positive_duration_passes(tmp_path):
    _write(tmp_path, "r1", _doc(1e-9))
    assert ARM(tmp_path) == []


def test_two_comparisons_with_positive_durations_pass(tmp_path):
    _write(tmp_path, "r1", _doc(1.0))
    _write(tmp_path, "r2", _doc(2.0))
    assert ARM(tmp_path) == []


def test_each_offending_comparison_is_reported_by_its_directory(tmp_path):
    _write(tmp_path, "r1", _doc(0))
    _write(tmp_path, "r2", _doc(-2.0))
    found = ARM(tmp_path)
    assert len(found) == 2
    assert found[0].startswith("r1: ")
    assert found[1].startswith("r2: ")


def test_a_directory_without_a_comparison_is_skipped(tmp_path):
    d = tmp_path / "benchmarks" / "results" / "gates" / "r1"
    d.mkdir(parents=True)
    (d / "no_gate.json").write_text(json.dumps(_doc(0)))
    assert ARM(tmp_path) == []


def test_a_zero_duration_beside_other_fields_still_breaks(tmp_path):
    _write(tmp_path, "r1", {"accuracy": {"duration_s": 0, "total": 12, "exact": 12, "passed": True}})
    assert len(ARM(tmp_path)) == 1


def test_a_tree_without_a_gates_directory_passes(tmp_path):
    assert ARM(tmp_path) == []
