"""A gate comparison's sample count is the number of rate samples it files."""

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

ARM = crs._a_comparison_sample_counts_count_the_rate_samples_they_file_unbound


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    if doc is not None:
        (d / "comparison.json").write_text(json.dumps(doc))


def _doc(metrics):
    return {"metrics": metrics}


def _side(samples, values):
    return {"samples": samples, "primary_tok_s_values": values}


def test_counts_matching_the_rate_list_pass(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": {"baseline": _side(2, [1.0, 2.0]), "candidate": _side(2, [3.0, 4.0])}}))
    assert ARM(tmp_path) == []


def test_a_baseline_count_short_of_its_list_breaks(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": {"baseline": _side(1, [1.0, 2.0])}}))
    assert ARM(tmp_path) == [
        "r1: the baseline of decode_b8 declares 1 samples where it files 2 rate samples"
    ]


def test_a_candidate_count_long_of_its_list_breaks(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": {"baseline": _side(2, [1.0, 2.0]), "candidate": _side(3, [3.0, 4.0])}}))
    assert ARM(tmp_path) == [
        "r1: the candidate of decode_b8 declares 3 samples where it files 2 rate samples"
    ]


def test_a_zero_count_against_an_empty_list_passes(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": {"baseline": _side(0, [])}}))
    assert ARM(tmp_path) == []


def test_a_zero_count_against_a_filled_list_breaks(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": {"baseline": _side(0, [1.0])}}))
    assert ARM(tmp_path) == [
        "r1: the baseline of decode_b8 declares 0 samples where it files 1 rate samples"
    ]


def test_a_side_without_a_count_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": {"baseline": {"primary_tok_s_values": [1.0]}}}))
    assert ARM(tmp_path) == []


def test_a_side_without_a_rate_list_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": {"baseline": {"samples": 4}}}))
    assert ARM(tmp_path) == []


def test_a_count_that_is_not_an_integer_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": {"baseline": _side(2.5, [1.0, 2.0])}}))
    assert ARM(tmp_path) == []


def test_a_count_that_is_a_string_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": {"baseline": _side("2", [1.0, 2.0])}}))
    assert ARM(tmp_path) == []


def test_a_boolean_count_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": {"baseline": _side(True, [1.0, 2.0])}}))
    assert ARM(tmp_path) == []


def test_a_rate_list_that_is_not_a_list_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": {"baseline": _side(2, 2.0)}}))
    assert ARM(tmp_path) == []


def test_a_case_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": [_side(1, [1.0, 2.0])]}))
    assert ARM(tmp_path) == []


def test_a_comparison_without_metrics_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"run_id": "r1"})
    assert ARM(tmp_path) == []


def test_a_side_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": {"baseline": [1.0, 2.0]}}))
    assert ARM(tmp_path) == []


def test_the_ttft_list_is_not_judged(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": {"baseline": {"samples": 2, "primary_tok_s_values": [1.0, 2.0], "ttft_values": [7.0]}}}))
    assert ARM(tmp_path) == []


def test_a_baseline_break_is_reported_before_a_candidate_one(tmp_path):
    _write(tmp_path, "r1", _doc({"decode_b8": {"baseline": _side(1, [1.0, 2.0]), "candidate": _side(9, [3.0])}}))
    assert ARM(tmp_path) == [
        "r1: the baseline of decode_b8 declares 1 samples where it files 2 rate samples"
    ]


def test_a_tree_without_a_gates_directory_passes(tmp_path):
    assert ARM(tmp_path) == []
