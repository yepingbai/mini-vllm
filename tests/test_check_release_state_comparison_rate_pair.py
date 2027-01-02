"""A gate comparison's published rate pair is ordered."""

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

ARM = crs._a_comparison_published_rate_pair_is_ordered_unbound


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    (d / "comparison.json").write_text(json.dumps(doc))


def _doc(metrics):
    return {"metrics": metrics}


def _side(whole, decode):
    side = {"primary_tok_s": decode}
    if whole is not None:
        side["out_tok_s"] = whole
    if decode is not None:
        side["decode_tok_s"] = decode
    return side


def test_an_ordered_pair_passes(tmp_path):
    _write(tmp_path, "r1", _doc({"c": {"baseline": _side(29.5, 79.8)}}))
    assert ARM(tmp_path) == []


def test_an_equal_pair_passes(tmp_path):
    _write(tmp_path, "r1", _doc({"c": {"candidate": _side(5.0, 5.0)}}))
    assert ARM(tmp_path) == []


def test_no_decode_rate_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc({"c": {"baseline": _side(29.5, None)}}))
    assert ARM(tmp_path) == []


def test_no_end_to_end_rate_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc({"c": {"baseline": _side(None, 79.8)}}))
    assert ARM(tmp_path) == []


def test_an_inverted_pair_breaks(tmp_path):
    _write(tmp_path, "r1", _doc({"c": {"baseline": _side(80.0, 79.8)}}))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json publishes c.baseline out_tok_s 80.0 above its "
        "decode_tok_s 79.8"
    ]


def test_an_inverted_candidate_breaks(tmp_path):
    _write(tmp_path, "r1", _doc({"c": {"candidate": _side(2, 1)}}))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json publishes c.candidate out_tok_s 2 above its "
        "decode_tok_s 1"
    ]


def test_both_sides_are_reported(tmp_path):
    _write(tmp_path, "r1", _doc({"c": {"baseline": _side(9, 1), "candidate": _side(8, 1)}}))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json publishes c.baseline out_tok_s 9 above its decode_tok_s 1",
        "gates/r1/comparison.json publishes c.candidate out_tok_s 8 above its decode_tok_s 1",
    ]


def test_string_rates_are_skipped(tmp_path):
    _write(tmp_path, "r1", _doc({"c": {"baseline": {"out_tok_s": "80", "decode_tok_s": 1}}}))
    assert ARM(tmp_path) == []


def test_boolean_rates_are_skipped(tmp_path):
    _write(tmp_path, "r1", _doc({"c": {"baseline": {"out_tok_s": True, "decode_tok_s": 1}}}))
    assert ARM(tmp_path) == []


def test_a_null_rate_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc({"c": {"baseline": {"out_tok_s": None, "decode_tok_s": 1}}}))
    assert ARM(tmp_path) == []


def test_a_side_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc({"c": {"baseline": [1, 2]}}))
    assert ARM(tmp_path) == []


def test_a_case_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc({"c": 3}))
    assert ARM(tmp_path) == []


def test_a_missing_metrics_block_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": {}})
    assert ARM(tmp_path) == []


def test_a_comparison_that_is_not_an_object_is_skipped(tmp_path):
    d = tmp_path / "benchmarks" / "results" / "gates" / "r1"
    d.mkdir(parents=True)
    (d / "comparison.json").write_text("[]")
    assert ARM(tmp_path) == []


def test_two_cases_are_read_in_name_order(tmp_path):
    _write(tmp_path, "r1", _doc({"b_case": {"baseline": _side(4, 1)},
                                 "a_case": {"baseline": _side(5, 1)}}))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json publishes a_case.baseline out_tok_s 5 above its decode_tok_s 1",
        "gates/r1/comparison.json publishes b_case.baseline out_tok_s 4 above its decode_tok_s 1",
    ]


def test_a_missing_gates_directory_is_silent(tmp_path):
    assert ARM(tmp_path) == []
