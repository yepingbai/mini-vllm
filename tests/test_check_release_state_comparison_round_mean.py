"""A gate comparison's round index is the mean of the case ratios it files."""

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

ARM = crs._a_comparison_round_index_is_the_mean_of_its_cases_unbound


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    (d / "comparison.json").write_text(json.dumps(doc))


def _row(index, b8=1.08, b1=1.08, pf=1.08, number=1):
    return {"round": number, "perf_index": index, "decode_b8": b8,
            "decode_b1": b1, "prefill_512": pf}


def _doc(rows):
    return {"rounds": rows}


def test_one_ratio_in_every_case_passes(tmp_path):
    _write(tmp_path, "r1", _doc([_row(1.08)]))
    assert ARM(tmp_path) == []


def test_mixed_ratios_with_their_mean_pass(tmp_path):
    _write(tmp_path, "r1", _doc([_row(1.0, b8=2.0, b1=0.5, pf=1.0)]))
    assert ARM(tmp_path) == []


def test_several_rounds_pass(tmp_path):
    _write(tmp_path, "r1", _doc([_row(1.08, number=1), _row(1.0, b8=2.0, b1=0.5, pf=1.0, number=2)]))
    assert ARM(tmp_path) == []


def test_an_index_below_the_mean_breaks(tmp_path):
    _write(tmp_path, "r1", _doc([_row(0.9, b8=2.0, b1=0.5, pf=1.0)]))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json files round 1 at perf_index 0.9,"
        " but the three case ratios it files have the mean 1.0"
    ]


def test_an_index_above_the_mean_breaks(tmp_path):
    _write(tmp_path, "r1", _doc([_row(1.08, b8=2.0, b1=0.5, pf=1.0)]))
    assert len(ARM(tmp_path)) == 1


def test_a_copied_index_breaks(tmp_path):
    _write(tmp_path, "r1", _doc([_row(1.08, number=1), _row(1.08, b8=2.0, b1=0.5, pf=1.0, number=2)]))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json files round 2 at perf_index 1.08,"
        " but the three case ratios it files have the mean 1.0"
    ]


def test_a_missing_index_skips(tmp_path):
    row = _row(1.08)
    del row["perf_index"]
    _write(tmp_path, "r1", _doc([row]))
    assert ARM(tmp_path) == []


def test_a_missing_ratio_skips(tmp_path):
    row = _row(1.0, b8=1.2, b1=0.9)
    del row["prefill_512"]
    _write(tmp_path, "r1", _doc([row]))
    assert ARM(tmp_path) == []


def test_a_ratio_that_is_a_string_skips(tmp_path):
    _write(tmp_path, "r1", _doc([_row(1.0, b8="1.2")]))
    assert ARM(tmp_path) == []


def test_a_ratio_that_is_zero_skips(tmp_path):
    _write(tmp_path, "r1", _doc([_row(1.0, b8=0.0)]))
    assert ARM(tmp_path) == []


def test_a_ratio_that_is_negative_skips(tmp_path):
    _write(tmp_path, "r1", _doc([_row(1.0, b8=-1.2)]))
    assert ARM(tmp_path) == []


def test_an_index_that_is_zero_skips(tmp_path):
    _write(tmp_path, "r1", _doc([_row(0.0)]))
    assert ARM(tmp_path) == []


def test_a_bool_index_skips(tmp_path):
    _write(tmp_path, "r1", _doc([_row(True)]))
    assert ARM(tmp_path) == []


def test_a_bool_ratio_skips(tmp_path):
    _write(tmp_path, "r1", _doc([_row(1.0, b8=True)]))
    assert ARM(tmp_path) == []


def test_a_round_that_is_not_an_object_skips(tmp_path):
    _write(tmp_path, "r1", {"rounds": [1, 2]})
    assert ARM(tmp_path) == []


def test_a_missing_rounds_skips(tmp_path):
    _write(tmp_path, "r1", {})
    assert ARM(tmp_path) == []


def test_a_doc_that_is_not_an_object_skips(tmp_path):
    d = tmp_path / "benchmarks" / "results" / "gates" / "r1"
    d.mkdir(parents=True)
    (d / "comparison.json").write_text(json.dumps([1, 2]))
    assert ARM(tmp_path) == []


def test_a_missing_gates_directory_passes(tmp_path):
    assert ARM(tmp_path) == []


def test_each_breaking_round_is_named(tmp_path):
    _write(tmp_path, "r1", _doc([_row(0.9, b8=2.0, b1=0.5, pf=1.0, number=1),
                                 _row(1.08, number=2)]))
    _write(tmp_path, "r2", _doc([_row(1.08, b8=2.0, b1=0.5, pf=1.0, number=1)]))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json files round 1 at perf_index 0.9,"
        " but the three case ratios it files have the mean 1.0",
        "gates/r2/comparison.json files round 1 at perf_index 1.08,"
        " but the three case ratios it files have the mean 1.0",
    ]
