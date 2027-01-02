"""A gate comparison's accuracy block names the golden prompts it swept."""

import hashlib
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

ARM = crs._a_comparison_accuracy_read_the_golden_prompts_it_files_unbound

PROMPTS = b'{"cases": []}'
DIGEST = hashlib.sha256(PROMPTS).hexdigest()
OTHER = "0" * 64


def _write(root: Path, name: str, doc, prompts=PROMPTS) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    if prompts is not None:
        golden = root / "benchmarks" / "golden" / "golden.json"
        golden.parent.mkdir(parents=True, exist_ok=True)
        golden.write_bytes(prompts)
    (d / "comparison.json").write_text(json.dumps(doc))


def _doc(filed, named="benchmarks/golden/golden.json"):
    return {"config": {"golden": named}, "accuracy": {"golden_sha256": filed}}


def test_a_block_that_names_the_tree_digest_passes(tmp_path):
    _write(tmp_path, "r1", _doc(DIGEST))
    assert ARM(tmp_path) == []


def test_a_block_that_names_another_digest_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(OTHER))
    assert ARM(tmp_path) == [
        f"r1: its accuracy block names golden prompts {OTHER!r} where "
        f"benchmarks/golden/golden.json on the tree digests to {DIGEST!r}"
    ]


def test_a_block_without_a_digest_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": {"golden": "benchmarks/golden/golden.json"}, "accuracy": {}})
    assert ARM(tmp_path) == []


def test_a_config_without_a_golden_path_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": {}, "accuracy": {"golden_sha256": OTHER}})
    assert ARM(tmp_path) == []


def test_a_comparison_without_a_config_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"accuracy": {"golden_sha256": OTHER}})
    assert ARM(tmp_path) == []


def test_a_golden_path_that_is_not_on_the_tree_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc(OTHER, "benchmarks/golden/missing.json"), prompts=None)
    assert ARM(tmp_path) == []


def test_a_digest_that_is_not_a_string_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc(7))
    assert ARM(tmp_path) == []


def test_an_empty_digest_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc(""))
    assert ARM(tmp_path) == []


def test_an_empty_golden_path_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc(OTHER, ""))
    assert ARM(tmp_path) == []


def test_a_digest_that_differs_in_case_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(DIGEST.upper()))
    assert len(ARM(tmp_path)) == 1


def test_a_digest_of_other_prompts_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(DIGEST), prompts=b"{}")
    assert len(ARM(tmp_path)) == 1


def test_two_comparisons_naming_the_same_golden_both_pass(tmp_path):
    _write(tmp_path, "r1", _doc(DIGEST))
    _write(tmp_path, "r2", _doc(DIGEST))
    assert ARM(tmp_path) == []


def test_each_comparison_is_reported_by_its_directory(tmp_path):
    _write(tmp_path, "r1", _doc(DIGEST))
    _write(tmp_path, "r2", _doc(OTHER))
    assert len(ARM(tmp_path)) == 1
    assert ARM(tmp_path)[0].startswith("r2: ")


def test_a_directory_without_a_comparison_is_skipped(tmp_path):
    d = tmp_path / "benchmarks" / "results" / "gates" / "r1"
    d.mkdir(parents=True)
    (d / "no_gate.json").write_text(json.dumps(_doc(OTHER)))
    assert ARM(tmp_path) == []


def test_a_comparison_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", ["x"])
    assert ARM(tmp_path) == []


def test_an_accuracy_block_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": {"golden": "benchmarks/golden/golden.json"}, "accuracy": "ok"})
    assert ARM(tmp_path) == []


def test_a_tree_without_a_gates_directory_passes(tmp_path):
    assert ARM(tmp_path) == []
