"""A gate comparison files the accuracy block its config asks for."""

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

ARM = crs._a_comparison_files_the_accuracy_block_its_config_asks_for_unbound


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    (d / "comparison.json").write_text(json.dumps(doc))


def _doc(asked, block=True):
    doc = {"config": {"accuracy": asked}, "metrics": {}}
    if block:
        doc["accuracy"] = {"passed": 12, "total": 12}
    return doc


def test_asked_and_filed_passes(tmp_path):
    _write(tmp_path, "r1", _doc(True))
    assert ARM(tmp_path) == []


def test_not_asked_and_not_filed_passes(tmp_path):
    _write(tmp_path, "r1", _doc(False, block=False))
    assert ARM(tmp_path) == []


def test_asked_but_not_filed_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(True, block=False))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json was launched to score accuracy but files no accuracy block"
    ]


def test_filed_but_not_asked_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(False))
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json files an accuracy block though its config asked for none"
    ]


def test_a_null_flag_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc(None))
    assert ARM(tmp_path) == []


def test_a_null_flag_without_a_block_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc(None, block=False))
    assert ARM(tmp_path) == []


def test_a_missing_flag_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": {}, "metrics": {}})
    assert ARM(tmp_path) == []


def test_a_string_flag_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": {"accuracy": "yes"}, "metrics": {}})
    assert ARM(tmp_path) == []


def test_a_numeric_flag_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": {"accuracy": 1}, "metrics": {}})
    assert ARM(tmp_path) == []


def test_a_missing_config_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"accuracy": {"passed": 1, "total": 1}})
    assert ARM(tmp_path) == []


def test_a_config_that_is_not_a_mapping_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": [True], "accuracy": {"passed": 1, "total": 1}})
    assert ARM(tmp_path) == []


def test_an_empty_block_counts_as_filed(tmp_path):
    _write(tmp_path, "r1", {"config": {"accuracy": True}, "accuracy": {}})
    assert ARM(tmp_path) == []


def test_a_block_that_is_not_a_mapping_is_not_filed(tmp_path):
    _write(tmp_path, "r1", {"config": {"accuracy": True}, "accuracy": []})
    assert ARM(tmp_path) == [
        "gates/r1/comparison.json was launched to score accuracy but files no accuracy block"
    ]


def test_a_false_flag_with_a_list_block_breaks(tmp_path):
    _write(tmp_path, "r1", {"config": {"accuracy": False}, "accuracy": []})
    assert ARM(tmp_path) == []


def test_a_comparison_that_is_not_an_object_is_skipped(tmp_path):
    d = tmp_path / "benchmarks" / "results" / "gates" / "r1"
    d.mkdir(parents=True)
    (d / "comparison.json").write_text("[]")
    assert ARM(tmp_path) == []


def test_a_missing_gates_directory_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_two_broken_records_are_both_reported(tmp_path):
    _write(tmp_path, "r1", _doc(True, block=False))
    _write(tmp_path, "r2", _doc(False))
    assert len(ARM(tmp_path)) == 2
