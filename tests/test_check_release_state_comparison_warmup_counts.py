"""A gate comparison's warm-up counts are counts."""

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

ARM = crs._a_comparison_warmup_counts_are_counts_unbound


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    (d / "comparison.json").write_text(json.dumps(doc))


def _doc(**config):
    return {"config": config}


def test_whole_counts_pass(tmp_path):
    _write(tmp_path, "r1", _doc(burn_in=1, cooldown=0.5))
    assert ARM(tmp_path) == []


def test_zero_counts_pass(tmp_path):
    _write(tmp_path, "r1", _doc(burn_in=0, cooldown=0))
    assert ARM(tmp_path) == []


def test_an_integral_float_cooldown_passes(tmp_path):
    _write(tmp_path, "r1", _doc(burn_in=2, cooldown=1.0))
    assert ARM(tmp_path) == []


def test_an_absent_warm_up_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc(rounds=4))
    assert ARM(tmp_path) == []


def test_a_float_burn_in_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(burn_in=1.5))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json declares burn_in as 1.5, "
        "which is not a whole number of samples"
    ]


def test_a_string_burn_in_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(burn_in="1"))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json declares burn_in as '1', "
        "which is not a whole number of samples"
    ]


def test_a_boolean_burn_in_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(burn_in=True))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json declares burn_in as True, "
        "which is not a whole number of samples"
    ]


def test_a_negative_burn_in_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(burn_in=-2))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json declares burn_in as -2, "
        "which is a negative number of samples"
    ]


def test_a_string_cooldown_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(cooldown="1s"))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json declares cooldown as '1s', "
        "which is not a number of seconds"
    ]


def test_a_boolean_cooldown_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(cooldown=False))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json declares cooldown as False, "
        "which is not a number of seconds"
    ]


def test_a_negative_cooldown_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(cooldown=-0.5))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json declares cooldown as -0.5, "
        "which is a negative pause"
    ]


def test_an_infinite_cooldown_breaks(tmp_path):
    doc = _doc(burn_in=1)
    doc["config"]["cooldown"] = float("inf")
    _write(tmp_path, "r1", doc)
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json declares cooldown as inf, "
        "which is not a finite pause"
    ]


def test_a_nan_cooldown_breaks(tmp_path):
    doc = _doc(burn_in=1)
    doc["config"]["cooldown"] = float("nan")
    _write(tmp_path, "r1", doc)
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json declares cooldown as nan, "
        "which is not a finite pause"
    ]


def test_only_a_burn_in_is_read(tmp_path):
    _write(tmp_path, "r1", _doc(burn_in=3))
    assert ARM(tmp_path) == []


def test_a_missing_config_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"rounds": []})
    assert ARM(tmp_path) == []


def test_a_comparison_that_is_not_an_object_is_skipped(tmp_path):
    d = tmp_path / "benchmarks" / "results" / "gates" / "r1"
    d.mkdir(parents=True)
    (d / "comparison.json").write_text("[]")
    assert ARM(tmp_path) == []


def test_a_missing_gates_directory_is_silent(tmp_path):
    assert ARM(tmp_path) == []
