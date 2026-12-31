"""A gate comparison's accuracy block was run on the weights the comparison names."""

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

ARM = crs._a_comparison_accuracy_read_the_weights_the_comparison_names_unbound

A = "a" * 64
B = "b" * 64


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    if doc is not None:
        (d / "comparison.json").write_text(json.dumps(doc))


def _doc(named, read):
    return {"model_sha256": named, "accuracy": {"model_sha256": read}}


def test_a_block_that_names_the_same_weights_passes(tmp_path):
    _write(tmp_path, "r1", _doc(A, A))
    assert ARM(tmp_path) == []


def test_a_block_that_names_other_weights_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(A, B))
    assert ARM(tmp_path) == [
        f"r1: its accuracy block was run on {B!r} where the comparison names {A!r}"
    ]


def test_a_block_that_names_no_weights_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"model_sha256": A, "accuracy": {}})
    assert ARM(tmp_path) == []


def test_a_comparison_without_a_digest_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"accuracy": {"model_sha256": A}})
    assert ARM(tmp_path) == []


def test_a_comparison_without_an_accuracy_block_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"model_sha256": A, "metrics": {}})
    assert ARM(tmp_path) == []


def test_a_digest_that_is_not_a_string_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"model_sha256": 7, "accuracy": {"model_sha256": A}})
    assert ARM(tmp_path) == []


def test_an_accuracy_digest_that_is_not_a_string_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"model_sha256": A, "accuracy": {"model_sha256": 7}})
    assert ARM(tmp_path) == []


def test_a_block_that_names_an_empty_digest_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(A, ""))
    assert len(ARM(tmp_path)) == 1


def test_a_comparison_that_names_an_empty_digest_breaks(tmp_path):
    _write(tmp_path, "r1", _doc("", A))
    assert len(ARM(tmp_path)) == 1


def test_a_digest_that_differs_only_in_case_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(A, A.upper()))
    assert len(ARM(tmp_path)) == 1


def test_a_digest_that_differs_in_one_character_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(A, "a" * 63 + "c"))
    assert len(ARM(tmp_path)) == 1


def test_an_accuracy_block_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"model_sha256": A, "accuracy": "pass"})
    assert ARM(tmp_path) == []


def test_each_comparison_is_reported_by_its_directory(tmp_path):
    _write(tmp_path, "r1", _doc(A, A))
    _write(tmp_path, "r2", _doc(A, B))
    assert len(ARM(tmp_path)) == 1
    assert ARM(tmp_path)[0].startswith("r2: ")


def test_every_comparison_is_read(tmp_path):
    _write(tmp_path, "r1", _doc(A, B))
    _write(tmp_path, "r2", _doc(B, A))
    assert len(ARM(tmp_path)) == 2


def test_a_directory_without_a_comparison_is_skipped(tmp_path):
    d = tmp_path / "benchmarks" / "results" / "gates" / "r1"
    d.mkdir(parents=True)
    (d / "no_gate.json").write_text(json.dumps(_doc(A, B)))
    assert ARM(tmp_path) == []


def test_a_comparison_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", [A])
    assert ARM(tmp_path) == []


def test_a_tree_without_a_gates_directory_passes(tmp_path):
    assert ARM(tmp_path) == []
