"""A gate comparison's accuracy block ran on the branch the comparison timed."""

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

ARM = crs._a_comparison_accuracy_read_the_branch_the_comparison_timed_unbound

A = "bench-dev-improved-214924-agent1"
B = "bench-dev-improved-000000-agent1"


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    if doc is not None:
        (d / "comparison.json").write_text(json.dumps(doc))


def _doc(timed, read):
    return {"candidate": {"branch": timed}, "accuracy": {"git_branch": read}}


def test_a_block_run_on_the_timed_branch_passes(tmp_path):
    _write(tmp_path, "r1", _doc(A, A))
    assert ARM(tmp_path) == []


def test_a_block_run_on_another_branch_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(A, B))
    assert ARM(tmp_path) == [
        f"r1: its accuracy block was run on branch {B!r} where the comparison timed {A!r}"
    ]


def test_a_block_that_files_no_branch_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"candidate": {"branch": A}, "accuracy": {}})
    assert ARM(tmp_path) == []


def test_a_comparison_without_a_candidate_branch_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"candidate": {}, "accuracy": {"git_branch": A}})
    assert ARM(tmp_path) == []


def test_a_comparison_without_a_candidate_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"accuracy": {"git_branch": A}})
    assert ARM(tmp_path) == []


def test_a_candidate_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"candidate": A, "accuracy": {"git_branch": A}})
    assert ARM(tmp_path) == []


def test_a_branch_that_is_not_a_string_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"candidate": {"branch": 7}, "accuracy": {"git_branch": A}})
    assert ARM(tmp_path) == []


def test_a_block_branch_that_is_not_a_string_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"candidate": {"branch": A}, "accuracy": {"git_branch": 7}})
    assert ARM(tmp_path) == []


def test_a_block_that_names_an_empty_branch_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(A, ""))
    assert len(ARM(tmp_path)) == 1


def test_a_comparison_that_names_an_empty_branch_breaks(tmp_path):
    _write(tmp_path, "r1", _doc("", A))
    assert len(ARM(tmp_path)) == 1


def test_a_branch_that_differs_in_case_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(A, A.upper()))
    assert len(ARM(tmp_path)) == 1


def test_a_branch_that_adds_a_suffix_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(A, A + "-r2"))
    assert len(ARM(tmp_path)) == 1


def test_a_comparison_without_an_accuracy_block_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"candidate": {"branch": A}, "metrics": {}})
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


def test_a_tree_without_a_gates_directory_passes(tmp_path):
    assert ARM(tmp_path) == []
