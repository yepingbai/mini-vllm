"""A gate comparison's rounds file a positive finite ratio per configured case."""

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

ARM = crs._a_comparison_rounds_file_a_measurable_ratio_for_each_case_unbound


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    if doc is not None:
        (d / "comparison.json").write_text(json.dumps(doc))


def _doc(cases, *rounds):
    return {"config": {"cases": cases}, "rounds": [dict(r) for r in rounds]}


def _round(label, **values):
    doc = {"round": label}
    doc.update(values)
    return doc


def test_positive_ratios_pass(tmp_path):
    _write(tmp_path, "r1", _doc(["decode_b8", "decode_b1"], _round(1, decode_b8=1.02, decode_b1=0.99)))
    assert ARM(tmp_path) == []


def test_a_null_ratio_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(["decode_b8"], _round(1, decode_b8=None)))
    assert ARM(tmp_path) == [
        "r1: round 1 files None for the case decode_b8, which is not a positive finite ratio"
    ]


def test_a_string_ratio_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(["decode_b8"], _round(1, decode_b8="1.02")))
    assert ARM(tmp_path) == [
        "r1: round 1 files '1.02' for the case decode_b8, which is not a positive finite ratio"
    ]


def test_a_zero_ratio_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(["decode_b8"], _round(1, decode_b8=0.0)))
    assert ARM(tmp_path) == [
        "r1: round 1 files 0.0 for the case decode_b8, which is not a positive finite ratio"
    ]


def test_a_negative_ratio_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(["decode_b8"], _round(1, decode_b8=-0.5)))
    assert ARM(tmp_path) == [
        "r1: round 1 files -0.5 for the case decode_b8, which is not a positive finite ratio"
    ]


def test_a_boolean_ratio_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(["decode_b8"], _round(1, decode_b8=True)))
    assert ARM(tmp_path) == [
        "r1: round 1 files True for the case decode_b8, which is not a positive finite ratio"
    ]


def test_an_infinite_ratio_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(["decode_b8"], _round(1, decode_b8=float("inf"))))
    assert ARM(tmp_path) == [
        "r1: round 1 files inf for the case decode_b8, which is not a positive finite ratio"
    ]


def test_a_nan_ratio_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(["decode_b8"], _round(1, decode_b8=float("nan"))))
    assert len(ARM(tmp_path)) == 1


def test_a_round_missing_the_case_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc(["decode_b8", "decode_b1"], _round(1, decode_b8=1.02)))
    assert ARM(tmp_path) == []


def test_a_comparison_without_a_case_list_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": {}, "rounds": [_round(1, decode_b8=None)]})
    assert ARM(tmp_path) == []


def test_a_comparison_without_rounds_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": {"cases": ["decode_b8"]}})
    assert ARM(tmp_path) == []


def test_a_round_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": {"cases": ["decode_b8"]}, "rounds": ["x", _round(2, decode_b8=1.0)]})
    assert ARM(tmp_path) == []


def test_a_case_name_that_is_not_a_string_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": {"cases": ["decode_b8", 7]}, "rounds": [_round(1, decode_b8=1.0)]})
    assert ARM(tmp_path) == []


def test_the_round_label_is_taken_from_the_document(tmp_path):
    _write(tmp_path, "r1", _doc(["decode_b8"], _round(3, decode_b8=0.0)))
    assert ARM(tmp_path) == [
        "r1: round 3 files 0.0 for the case decode_b8, which is not a positive finite ratio"
    ]


def test_a_round_without_a_label_falls_back_to_its_position(tmp_path):
    _write(tmp_path, "r1", _doc(["decode_b8"], {"decode_b8": 0.0}))
    assert ARM(tmp_path) == [
        "r1: round 1 files 0.0 for the case decode_b8, which is not a positive finite ratio"
    ]


def test_only_the_first_bad_round_per_comparison_is_reported(tmp_path):
    _write(tmp_path, "r1", _doc(["decode_b8"], _round(1, decode_b8=0.0), _round(2, decode_b8=-1.0)))
    assert len(ARM(tmp_path)) == 1


def test_a_tree_without_a_gates_directory_passes(tmp_path):
    assert ARM(tmp_path) == []
