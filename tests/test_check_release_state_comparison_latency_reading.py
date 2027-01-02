"""A gate comparison's latency reading is a non-negative duration."""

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

ARM = crs._a_comparison_latency_reading_is_a_duration_unbound


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    (d / "comparison.json").write_text(json.dumps(doc))


def _doc(values, side="candidate", case="decode_b8"):
    return {"metrics": {case: {side: {"ttft_values": values}}}}


def _message(name, case, side, position, reading):
    return (
        f"{name}: its {case} {side} files a first-token reading of {reading!r} at "
        f"position {position}, which is not a non-negative finite number of milliseconds"
    )


def test_a_positive_series_passes(tmp_path):
    _write(tmp_path, "r1", _doc([12.5, 13.0]))
    assert ARM(tmp_path) == []


def test_a_zero_reading_passes(tmp_path):
    _write(tmp_path, "r1", _doc([0]))
    assert ARM(tmp_path) == []


def test_a_whole_number_reading_passes(tmp_path):
    _write(tmp_path, "r1", _doc([7]))
    assert ARM(tmp_path) == []


def test_a_negative_reading_breaks(tmp_path):
    _write(tmp_path, "r1", _doc([12.5, -1.0]))
    assert ARM(tmp_path) == [_message("r1", "decode_b8", "candidate", 1, -1.0)]


def test_a_string_reading_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(["12.5"]))
    assert ARM(tmp_path) == [
        f"r1: its decode_b8 candidate files a first-token reading of '12.5' at position 0, "
        "which is not a duration"
    ]


def test_a_boolean_reading_breaks(tmp_path):
    _write(tmp_path, "r1", _doc([True]))
    assert ARM(tmp_path) == [
        "r1: its decode_b8 candidate files a first-token reading of True at position 0, "
        "which is not a duration"
    ]


def test_a_null_reading_breaks(tmp_path):
    _write(tmp_path, "r1", _doc([None]))
    assert ARM(tmp_path) == [
        "r1: its decode_b8 candidate files a first-token reading of None at position 0, "
        "which is not a duration"
    ]


def test_an_infinite_reading_breaks(tmp_path):
    _write(tmp_path, "r1", _doc([float("inf")]))
    assert ARM(tmp_path) == [_message("r1", "decode_b8", "candidate", 0, float("inf"))]


def test_a_nan_reading_breaks(tmp_path):
    _write(tmp_path, "r1", _doc([float("nan")]))
    got = ARM(tmp_path)
    assert len(got) == 1
    assert "position 0" in got[0]


def test_the_baseline_side_is_read(tmp_path):
    _write(tmp_path, "r1", _doc([-0.5], side="baseline"))
    assert ARM(tmp_path) == [_message("r1", "decode_b8", "baseline", 0, -0.5)]


def test_every_reading_is_read(tmp_path):
    _write(tmp_path, "r1", _doc([1.0, 2.0, -3.0]))
    assert ARM(tmp_path) == [_message("r1", "decode_b8", "candidate", 2, -3.0)]


def test_a_side_without_a_series_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"metrics": {"decode_b8": {"candidate": {"samples": 8}}}})
    assert ARM(tmp_path) == []


def test_an_empty_series_passes(tmp_path):
    _write(tmp_path, "r1", _doc([]))
    assert ARM(tmp_path) == []


def test_a_metrics_block_that_is_not_a_mapping_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"metrics": []})
    assert ARM(tmp_path) == []


def test_a_comparison_that_is_not_an_object_is_skipped(tmp_path):
    d = tmp_path / "benchmarks" / "results" / "gates" / "r1"
    d.mkdir(parents=True)
    (d / "comparison.json").write_text("[]")
    assert ARM(tmp_path) == []


def test_a_missing_gates_directory_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_one_bad_reading_does_not_hide_the_next(tmp_path):
    _write(tmp_path, "r1", _doc([-1.0]))
    _write(tmp_path, "r2", _doc(["x"]))
    assert len(ARM(tmp_path)) == 2
