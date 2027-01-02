"""A gate comparison files a load average of three non-negative numbers."""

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

ARM = crs._a_comparison_files_the_load_average_of_three_windows_unbound


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    if doc is not None:
        (d / "comparison.json").write_text(json.dumps(doc))


def _doc(average):
    return {"loadavg": average}


def test_three_quiet_windows_pass(tmp_path):
    _write(tmp_path, "r1", _doc([0.5, 0.4, 0.3]))
    assert ARM(tmp_path) == []


def test_three_zero_windows_pass(tmp_path):
    _write(tmp_path, "r1", _doc([0, 0, 0]))
    assert ARM(tmp_path) == []


def test_integer_windows_pass(tmp_path):
    _write(tmp_path, "r1", _doc([1, 2, 3]))
    assert ARM(tmp_path) == []


def test_two_windows_break(tmp_path):
    _write(tmp_path, "r1", _doc([0.5, 0.4]))
    assert ARM(tmp_path) == [
        "r1: its loadavg is [0.5, 0.4], not the three windows a load average names"
    ]


def test_four_windows_break(tmp_path):
    _write(tmp_path, "r1", _doc([0.5, 0.4, 0.3, 0.2]))
    assert ARM(tmp_path) == [
        "r1: its loadavg is [0.5, 0.4, 0.3, 0.2], not the three windows a load average names"
    ]


def test_a_negative_window_breaks(tmp_path):
    _write(tmp_path, "r1", _doc([0.5, -0.1, 0.3]))
    assert ARM(tmp_path) == [
        "r1: its loadavg holds -0.1, which is not a finite non-negative load"
    ]


def test_an_infinite_window_breaks(tmp_path):
    _write(tmp_path, "r1", _doc([0.5, float("inf"), 0.3]))
    assert len(ARM(tmp_path)) == 1


def test_a_not_a_number_window_breaks(tmp_path):
    _write(tmp_path, "r1", _doc([0.5, float("nan"), 0.3]))
    assert len(ARM(tmp_path)) == 1


def test_a_string_window_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(["0.5", 0.4, 0.3]))
    assert ARM(tmp_path) == [
        "r1: its loadavg holds '0.5', which is not a load figure"
    ]


def test_a_bool_window_breaks(tmp_path):
    _write(tmp_path, "r1", _doc([True, 0.4, 0.3]))
    assert len(ARM(tmp_path)) == 1


def test_a_nested_list_window_breaks(tmp_path):
    _write(tmp_path, "r1", _doc([[0.5], 0.4, 0.3]))
    assert len(ARM(tmp_path)) == 1


def test_a_load_average_that_is_not_a_list_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(0.5))
    assert ARM(tmp_path) == [
        "r1: its loadavg is 0.5, not the three windows a load average names"
    ]


def test_a_comparison_without_a_load_average_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"metrics": {}})
    assert ARM(tmp_path) == []


def test_a_null_load_average_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"loadavg": None})
    assert ARM(tmp_path) == []


def test_each_comparison_is_reported_by_its_directory(tmp_path):
    _write(tmp_path, "r1", _doc([0.5, 0.4, 0.3]))
    _write(tmp_path, "r2", _doc([0.5, 0.4]))
    assert len(ARM(tmp_path)) == 1
    assert ARM(tmp_path)[0].startswith("r2: ")


def test_a_directory_without_a_comparison_is_skipped(tmp_path):
    d = tmp_path / "benchmarks" / "results" / "gates" / "r1"
    d.mkdir(parents=True)
    (d / "no_gate.json").write_text(json.dumps(_doc([0.5])))
    assert ARM(tmp_path) == []


def test_a_tree_without_a_gates_directory_passes(tmp_path):
    assert ARM(tmp_path) == []
