"""A gate comparison files a finite positive index for every round it ran."""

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

ARM = crs._a_comparison_rounds_file_a_usable_perf_index_unbound


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    if doc is not None:
        (d / "comparison.json").write_text(json.dumps(doc))


def _doc(*indexes):
    return {"rounds": [{"round": i + 1, "perf_index": x} for i, x in enumerate(indexes)]}


def test_rounds_that_file_positive_ratios_pass(tmp_path):
    _write(tmp_path, "r1", _doc(1.02, 0.98, 1.05, 1.0))
    assert ARM(tmp_path) == []


def test_a_round_that_files_one_passes(tmp_path):
    _write(tmp_path, "r1", _doc(1.0))
    assert ARM(tmp_path) == []


def test_a_round_that_files_zero_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(1.0, 0.0))
    assert ARM(tmp_path) == [
        "r1: round 2 files perf_index=0.0, which is not a finite positive ratio"
    ]


def test_a_round_that_files_a_negative_ratio_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(-1.0))
    assert ARM(tmp_path) == [
        "r1: round 1 files perf_index=-1.0, which is not a finite positive ratio"
    ]


def test_a_round_that_files_an_infinity_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(float("inf")))
    assert len(ARM(tmp_path)) == 1


def test_a_round_that_files_a_not_a_number_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(float("nan")))
    assert len(ARM(tmp_path)) == 1


def test_a_round_that_files_a_string_breaks(tmp_path):
    _write(tmp_path, "r1", _doc("1.0"))
    assert ARM(tmp_path) == [
        "r1: round 1 files perf_index='1.0', which is not a number"
    ]


def test_a_round_that_files_nothing_breaks(tmp_path):
    _write(tmp_path, "r1", {"rounds": [{"round": 1}]})
    assert ARM(tmp_path) == [
        "r1: round 1 files perf_index=None, which is not a number"
    ]


def test_a_round_that_files_a_bool_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(True))
    assert len(ARM(tmp_path)) == 1


def test_a_comparison_without_rounds_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"metrics": {}})
    assert ARM(tmp_path) == []


def test_rounds_that_are_not_a_list_are_skipped(tmp_path):
    _write(tmp_path, "r1", {"rounds": {"round": 1, "perf_index": 1.0}})
    assert ARM(tmp_path) == []


def test_a_round_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"rounds": [1.0]})
    assert ARM(tmp_path) == []


def test_every_round_of_a_comparison_is_read(tmp_path):
    _write(tmp_path, "r1", _doc(1.0, -1.0, 0.0))
    assert len(ARM(tmp_path)) == 2


def test_each_comparison_is_reported_by_its_directory(tmp_path):
    _write(tmp_path, "r1", _doc(1.0))
    _write(tmp_path, "r2", _doc(0.0))
    assert len(ARM(tmp_path)) == 1
    assert ARM(tmp_path)[0].startswith("r2: ")


def test_a_directory_without_a_comparison_is_skipped(tmp_path):
    d = tmp_path / "benchmarks" / "results" / "gates" / "r1"
    d.mkdir(parents=True)
    (d / "no_gate.json").write_text(json.dumps(_doc(0.0)))
    assert ARM(tmp_path) == []


def test_a_tree_without_a_gates_directory_passes(tmp_path):
    assert ARM(tmp_path) == []


def test_a_round_without_a_number_is_still_reported(tmp_path):
    _write(tmp_path, "r1", {"rounds": [{"perf_index": 0}]})
    assert ARM(tmp_path) == [
        "r1: round None files perf_index=0, which is not a finite positive ratio"
    ]
