"""A gate comparison that claims a pass clears the bar its config declares."""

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

ARM = crs._a_comparison_a_pass_clears_the_bar_it_declares_unbound


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    (d / "comparison.json").write_text(json.dumps(doc))


def _doc(passed=True, index=1.05, bar=1.03, config=True):
    doc = {"passed": passed, "perf_index": index}
    if config is True:
        doc["config"] = {"min_perf_index": bar}
    elif config is not False:
        doc["config"] = config
    return doc


def test_a_pass_above_the_bar_passes(tmp_path):
    _write(tmp_path, "r1", _doc(index=1.05, bar=1.03))
    assert ARM(tmp_path) == []


def test_a_pass_exactly_on_the_bar_passes(tmp_path):
    _write(tmp_path, "r1", _doc(index=1.03, bar=1.03))
    assert ARM(tmp_path) == []


def test_a_pass_below_the_bar_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(index=1.01, bar=1.03))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json claims a pass at perf_index 1.01"
        " under the 1.03 bar its config declares"
    ]


def test_a_pass_well_below_the_bar_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(index=0.5, bar=1.03))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json claims a pass at perf_index 0.5"
        " under the 1.03 bar its config declares"
    ]


def test_a_failure_below_the_bar_passes(tmp_path):
    _write(tmp_path, "r1", _doc(passed=False, index=0.9, bar=1.03))
    assert ARM(tmp_path) == []


def test_a_failure_above_the_bar_passes(tmp_path):
    _write(tmp_path, "r1", _doc(passed=False, index=1.2, bar=1.03))
    assert ARM(tmp_path) == []


def test_a_missing_verdict_skips(tmp_path):
    _write(tmp_path, "r1", {"perf_index": 0.1, "config": {"min_perf_index": 1.03}})
    assert ARM(tmp_path) == []


def test_a_verdict_that_is_a_string_skips(tmp_path):
    _write(tmp_path, "r1", _doc(passed="true", index=0.1))
    assert ARM(tmp_path) == []


def test_a_missing_index_skips(tmp_path):
    _write(tmp_path, "r1", {"passed": True, "config": {"min_perf_index": 1.03}})
    assert ARM(tmp_path) == []


def test_a_missing_config_skips(tmp_path):
    _write(tmp_path, "r1", _doc(config=False))
    assert ARM(tmp_path) == []


def test_a_config_that_is_not_an_object_skips(tmp_path):
    _write(tmp_path, "r1", _doc(config=[1, 2]))
    assert ARM(tmp_path) == []


def test_a_missing_bar_skips(tmp_path):
    _write(tmp_path, "r1", {"passed": True, "perf_index": 0.1, "config": {}})
    assert ARM(tmp_path) == []


def test_a_bar_that_is_a_string_skips(tmp_path):
    _write(tmp_path, "r1", _doc(index=0.1, bar="1.03"))
    assert ARM(tmp_path) == []


def test_an_index_that_is_a_string_skips(tmp_path):
    _write(tmp_path, "r1", _doc(index="1.05"))
    assert ARM(tmp_path) == []


def test_a_bool_index_skips(tmp_path):
    _write(tmp_path, "r1", _doc(index=True, bar=1.03))
    assert ARM(tmp_path) == []


def test_a_bool_bar_skips(tmp_path):
    _write(tmp_path, "r1", _doc(index=0.1, bar=True))
    assert ARM(tmp_path) == []


def test_a_doc_that_is_not_an_object_skips(tmp_path):
    d = tmp_path / "benchmarks" / "results" / "gates" / "r1"
    d.mkdir(parents=True)
    (d / "comparison.json").write_text(json.dumps([1, 2, 3]))
    assert ARM(tmp_path) == []


def test_a_missing_gates_directory_passes(tmp_path):
    assert ARM(tmp_path) == []


def test_each_breaking_run_is_named(tmp_path):
    _write(tmp_path, "r1", _doc(index=1.00))
    _write(tmp_path, "r2", _doc(index=1.02))
    _write(tmp_path, "r3", _doc(index=1.09))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json claims a pass at perf_index 1.0"
        " under the 1.03 bar its config declares",
        "gates/r2/comparison.json claims a pass at perf_index 1.02"
        " under the 1.03 bar its config declares",
    ]
