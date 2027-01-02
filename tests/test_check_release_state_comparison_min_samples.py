"""A gate comparison side files at least the minimum samples its config declares."""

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

ARM = crs._a_comparison_sides_meet_the_minimum_sample_count_it_declares_unbound


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    if doc is not None:
        (d / "comparison.json").write_text(json.dumps(doc))


def _doc(minimum, metrics, **extra):
    doc = {"metrics": metrics}
    if minimum is not None:
        doc["config"] = {"min_samples": minimum}
    doc.update(extra)
    return doc


def _side(samples):
    return {"samples": samples}


def test_a_side_at_the_minimum_passes(tmp_path):
    _write(tmp_path, "r1", _doc(2, {"decode_b8": {"baseline": _side(2)}}))
    assert ARM(tmp_path) == []


def test_a_side_above_the_minimum_passes(tmp_path):
    _write(tmp_path, "r1", _doc(2, {"decode_b8": {"candidate": _side(8)}}))
    assert ARM(tmp_path) == []


def test_a_side_below_the_minimum_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(4, {"decode_b8": {"baseline": _side(3)}}))
    assert ARM(tmp_path) == [
        "r1: the baseline of decode_b8 files 3 samples, fewer than the minimum of 4 its own config declares"
    ]


def test_a_candidate_break_is_reported(tmp_path):
    _write(tmp_path, "r1", _doc(2, {"decode_b1": {"candidate": _side(1)}}))
    assert ARM(tmp_path) == [
        "r1: the candidate of decode_b1 files 1 samples, fewer than the minimum of 2 its own config declares"
    ]


def test_a_zero_sample_side_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(1, {"decode_b8": {"baseline": _side(0)}}))
    assert len(ARM(tmp_path)) == 1


def test_a_comparison_without_a_minimum_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc(None, {"decode_b8": {"baseline": _side(0)}}))
    assert ARM(tmp_path) == []


def test_a_minimum_that_is_a_string_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc("2", {"decode_b8": {"baseline": _side(0)}}))
    assert ARM(tmp_path) == []


def test_a_minimum_that_is_a_bool_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc(True, {"decode_b8": {"baseline": _side(0)}}))
    assert ARM(tmp_path) == []


def test_a_minimum_that_is_a_float_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc(2.0, {"decode_b8": {"baseline": _side(0)}}))
    assert ARM(tmp_path) == []


def test_a_side_without_a_sample_count_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc(2, {"decode_b8": {"baseline": {"primary_tok_s": 1.0}}}))
    assert ARM(tmp_path) == []


def test_a_sample_count_that_is_a_string_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc(2, {"decode_b8": {"baseline": _side("1")}}))
    assert ARM(tmp_path) == []


def test_a_side_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc(2, {"decode_b8": {"baseline": 8}}))
    assert ARM(tmp_path) == []


def test_a_case_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc(2, {"decode_b8": 8}))
    assert ARM(tmp_path) == []


def test_a_comparison_without_metrics_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": {"min_samples": 2}})
    assert ARM(tmp_path) == []


def test_a_comparison_without_a_config_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"metrics": {"decode_b8": {"baseline": _side(0)}}})
    assert ARM(tmp_path) == []


def test_a_baseline_break_is_reported_before_a_candidate_one(tmp_path):
    _write(tmp_path, "r1", _doc(4, {"decode_b8": {"baseline": _side(1), "candidate": _side(1)}}))
    assert len(ARM(tmp_path)) == 1


def test_a_tree_without_a_gates_directory_passes(tmp_path):
    assert ARM(tmp_path) == []
