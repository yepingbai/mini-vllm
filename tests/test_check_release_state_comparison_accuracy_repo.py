"""A gate comparison's accuracy block ran in the repo the comparison timed."""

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

ARM = crs._a_comparison_accuracy_read_the_repo_the_comparison_timed_unbound

REPO = "/data/home/lucasbai/code/mini-vllm"
OTHER = "/tmp/another-checkout"


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    (d / "comparison.json").write_text(json.dumps(doc))


def _doc(read, named=REPO):
    return {"candidate": {"repo": named}, "accuracy": {"repo": read}}


def test_a_block_that_names_the_timed_repo_passes(tmp_path):
    _write(tmp_path, "r1", _doc(REPO))
    assert ARM(tmp_path) == []


def test_a_block_that_names_another_repo_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(OTHER))
    assert ARM(tmp_path) == [
        f"r1: its accuracy block was run in repo {OTHER!r} where the comparison "
        f"timed {REPO!r}"
    ]


def test_a_block_without_a_repo_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"candidate": {"repo": REPO}, "accuracy": {}})
    assert ARM(tmp_path) == []


def test_a_candidate_without_a_repo_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"candidate": {}, "accuracy": {"repo": OTHER}})
    assert ARM(tmp_path) == []


def test_a_comparison_without_a_candidate_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"accuracy": {"repo": OTHER}})
    assert ARM(tmp_path) == []


def test_a_comparison_without_an_accuracy_block_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"candidate": {"repo": REPO}})
    assert ARM(tmp_path) == []


def test_an_accuracy_block_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"candidate": {"repo": REPO}, "accuracy": "ok"})
    assert ARM(tmp_path) == []


def test_a_candidate_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"candidate": "main", "accuracy": {"repo": OTHER}})
    assert ARM(tmp_path) == []


def test_a_repo_that_is_not_a_string_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"candidate": {"repo": REPO}, "accuracy": {"repo": 7}})
    assert ARM(tmp_path) == []


def test_a_named_repo_that_is_not_a_string_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"candidate": {"repo": 7}, "accuracy": {"repo": OTHER}})
    assert ARM(tmp_path) == []


def test_an_empty_repo_on_either_side_is_reported_only_when_both_are_strings(tmp_path):
    _write(tmp_path, "r1", _doc("", REPO))
    assert len(ARM(tmp_path)) == 1


def test_a_trailing_slash_is_a_different_repo(tmp_path):
    _write(tmp_path, "r1", _doc(REPO + "/"))
    assert len(ARM(tmp_path)) == 1


def test_a_case_difference_in_the_path_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(REPO.upper()))
    assert len(ARM(tmp_path)) == 1


def test_two_comparisons_naming_the_same_repo_both_pass(tmp_path):
    _write(tmp_path, "r1", _doc(REPO))
    _write(tmp_path, "r2", _doc(REPO))
    assert ARM(tmp_path) == []


def test_each_comparison_is_reported_by_its_directory(tmp_path):
    _write(tmp_path, "r1", _doc(OTHER))
    _write(tmp_path, "r2", _doc(REPO))
    found = ARM(tmp_path)
    assert len(found) == 1
    assert found[0].startswith("r1: ")


def test_a_comparison_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", ["x"])
    assert ARM(tmp_path) == []


def test_a_tree_without_a_gates_directory_passes(tmp_path):
    assert ARM(tmp_path) == []
