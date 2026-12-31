"""A gate comparison's ttft p50 is the median of the ttft samples it files."""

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

ARM = crs._a_comparison_ttft_p50_is_the_median_of_its_samples_unbound


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    if doc is not None:
        (d / "comparison.json").write_text(json.dumps(doc))


def _doc(metrics):
    return {"metrics": metrics}


def _side(p50, values):
    return {"ttft_p50_ms": p50, "ttft_values": values}


def test_an_odd_sample_count_passes(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": {"baseline": _side(3.0, [1.0, 3.0, 9.0])}}))
    assert ARM(tmp_path) == []


def test_an_even_sample_count_averages_the_middle_pair(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": {"baseline": _side(2.5, [1.0, 2.0, 3.0, 9.0])}}))
    assert ARM(tmp_path) == []


def test_an_odd_p50_off_the_middle_sample_breaks(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": {"baseline": _side(1.0, [1.0, 3.0, 9.0])}}))
    assert ARM(tmp_path) == [
        "r1: the baseline of decode_b8 files a p50 of 1.0 ms where its own samples give 3.0 ms"
    ]


def test_an_even_p50_off_the_middle_average_breaks(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": {"candidate": _side(2.0, [1.0, 2.0, 3.0, 9.0])}}))
    assert ARM(tmp_path) == [
        "r1: the candidate of decode_b8 files a p50 of 2.0 ms where its own samples give 2.5 ms"
    ]


def test_unsorted_samples_are_read_as_a_median(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": {"baseline": _side(3.0, [9.0, 1.0, 3.0])}}))
    assert ARM(tmp_path) == []


def test_a_p50_matching_within_the_tolerance_passes(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": {"baseline": _side(3.0 + 1e-12, [1.0, 3.0, 9.0])}}))
    assert ARM(tmp_path) == []


def test_a_p50_off_by_more_than_the_tolerance_breaks(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": {"baseline": _side(3.0 + 1e-6, [1.0, 3.0, 9.0])}}))
    assert len(ARM(tmp_path)) == 1


def test_a_single_sample_passes_when_it_is_the_p50(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": {"baseline": _side(7.5, [7.5])}}))
    assert ARM(tmp_path) == []


def test_a_side_without_a_p50_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": {"baseline": {"ttft_values": [1.0, 2.0]}}}))
    assert ARM(tmp_path) == []


def test_a_side_without_samples_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": {"baseline": {"ttft_p50_ms": 1.0}}}))
    assert ARM(tmp_path) == []


def test_an_empty_sample_list_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": {"baseline": _side(1.0, [])}}))
    assert ARM(tmp_path) == []


def test_a_p50_that_is_a_string_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": {"baseline": _side("3.0", [1.0, 3.0, 9.0])}}))
    assert ARM(tmp_path) == []


def test_samples_that_are_not_numbers_are_skipped(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": {"baseline": _side(3.0, [1.0, None, 9.0])}}))
    assert ARM(tmp_path) == []


def test_a_sample_list_that_is_not_a_list_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": {"baseline": _side(3.0, 3.0)}}))
    assert ARM(tmp_path) == []


def test_a_side_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": {"baseline": [1.0, 2.0]}}))
    assert ARM(tmp_path) == []


def test_a_baseline_break_is_reported_before_a_candidate_one(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": {"baseline": _side(9.0, [1.0, 3.0]), "candidate": _side(9.0, [1.0, 3.0])}}))
    assert ARM(tmp_path) == [
        "r1: the baseline of decode_b8 files a p50 of 9.0 ms where its own samples give 2.0 ms"
    ]


def test_a_tree_without_a_gates_directory_passes(tmp_path):
    assert ARM(tmp_path) == []
