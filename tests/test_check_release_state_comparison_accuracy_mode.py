"""A gate comparison's accuracy block checked the tokens in exact-token mode."""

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

ARM = crs._a_comparison_accuracy_mode_is_the_exact_match_it_files_unbound


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    if doc is not None:
        (d / "comparison.json").write_text(json.dumps(doc))


def _doc(mode):
    return {"accuracy": {"mode": mode}}


def test_the_exact_mode_passes(tmp_path):
    _write(tmp_path, "r1", _doc("exact"))
    assert ARM(tmp_path) == []


def test_a_looser_mode_breaks(tmp_path):
    _write(tmp_path, "r1", _doc("fuzzy"))
    assert ARM(tmp_path) == [
        "r1: its accuracy block checked the tokens in 'fuzzy', "
        "not in the exact-token mode its verdict is read as"
    ]


def test_a_mode_that_differs_in_case_breaks(tmp_path):
    _write(tmp_path, "r1", _doc("Exact"))
    assert len(ARM(tmp_path)) == 1


def test_an_empty_mode_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(""))
    assert len(ARM(tmp_path)) == 1


def test_a_mode_with_trailing_space_breaks(tmp_path):
    _write(tmp_path, "r1", _doc("exact "))
    assert len(ARM(tmp_path)) == 1


def test_a_block_without_a_mode_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"accuracy": {"total": 12}})
    assert ARM(tmp_path) == []


def test_a_mode_that_is_not_a_string_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc(1))
    assert ARM(tmp_path) == []


def test_a_null_mode_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc(None))
    assert ARM(tmp_path) == []


def test_a_comparison_without_an_accuracy_block_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"metrics": {}})
    assert ARM(tmp_path) == []


def test_an_accuracy_block_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"accuracy": "exact"})
    assert ARM(tmp_path) == []


def test_each_comparison_is_reported_by_its_directory(tmp_path):
    _write(tmp_path, "r1", _doc("exact"))
    _write(tmp_path, "r2", _doc("fuzzy"))
    assert len(ARM(tmp_path)) == 1
    assert ARM(tmp_path)[0].startswith("r2: ")


def test_every_comparison_is_read(tmp_path):
    _write(tmp_path, "r1", _doc("fuzzy"))
    _write(tmp_path, "r2", _doc("prefix"))
    assert len(ARM(tmp_path)) == 2


def test_a_comparison_without_an_accuracy_block_beside_a_broken_one(tmp_path):
    _write(tmp_path, "r1", {"accuracy": {}})
    _write(tmp_path, "r2", _doc("fuzzy"))
    assert len(ARM(tmp_path)) == 1


def test_a_directory_without_a_comparison_is_skipped(tmp_path):
    d = tmp_path / "benchmarks" / "results" / "gates" / "r1"
    d.mkdir(parents=True)
    (d / "no_gate.json").write_text(json.dumps(_doc("fuzzy")))
    assert ARM(tmp_path) == []


def test_a_comparison_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", ["exact"])
    assert ARM(tmp_path) == []


def test_a_comparison_that_is_not_readable_json_is_skipped(tmp_path):
    d = tmp_path / "benchmarks" / "results" / "gates" / "r1"
    d.mkdir(parents=True)
    (d / "comparison.json").write_text("{not json")
    assert ARM(tmp_path) == []


def test_a_tree_without_a_gates_directory_passes(tmp_path):
    assert ARM(tmp_path) == []
