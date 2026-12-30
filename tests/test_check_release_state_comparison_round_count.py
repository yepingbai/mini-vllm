"""A gate comparison declares the number of rounds it files."""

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

ARM = crs._a_comparison_counts_the_rounds_it_files_unbound


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    if doc is not None:
        (d / "comparison.json").write_text(json.dumps(doc))


def _doc(count, rounds):
    return {"config": {"rounds": count}, "rounds": rounds}


def test_a_comparison_that_counts_its_rounds_passes(tmp_path):
    _write(tmp_path, "r1", _doc(4, [{"round": 1}, {"round": 2}, {"round": 3}, {"round": 4}]))
    assert ARM(tmp_path) == []


def test_a_comparison_that_declares_more_rounds_than_it_files_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(4, [{"round": 1}]))
    assert ARM(tmp_path) == ["r1: declares 4 rounds where it files 1"]


def test_a_comparison_that_declares_fewer_rounds_than_it_files_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(1, [{"round": 1}, {"round": 2}]))
    assert ARM(tmp_path) == ["r1: declares 1 rounds where it files 2"]


def test_a_count_of_zero_against_an_empty_list_passes(tmp_path):
    _write(tmp_path, "r1", _doc(0, []))
    assert ARM(tmp_path) == []


def test_every_comparison_is_judged(tmp_path):
    _write(tmp_path, "a", _doc(2, [{"round": 1}, {"round": 2}]))
    _write(tmp_path, "b", _doc(2, [{"round": 1}]))
    _write(tmp_path, "c", _doc(1, [{"round": 1}, {"round": 2}]))
    bad = ARM(tmp_path)
    assert len(bad) == 2
    assert bad[0].startswith("b: declares 2")
    assert bad[1].startswith("c: declares 1")


def test_a_comparison_without_a_config_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"rounds": [{"round": 1}]})
    assert ARM(tmp_path) == []


def test_a_comparison_without_rounds_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": {"rounds": 4}})
    assert ARM(tmp_path) == []


def test_a_boolean_count_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc(True, [{"round": 1}]))
    assert ARM(tmp_path) == []


def test_a_fractional_count_is_skipped(tmp_path):
    _write(tmp_path, "r1", _doc(4.5, [{"round": 1}]))
    assert ARM(tmp_path) == []


def test_a_comparison_without_a_count_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": {"threads": 8}, "rounds": [{"round": 1}]})
    assert ARM(tmp_path) == []


def test_a_comparison_whose_config_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": [1], "rounds": [{"round": 1}]})
    assert ARM(tmp_path) == []


def test_a_comparison_whose_rounds_is_not_a_list_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": {"rounds": 4}, "rounds": 4})
    assert ARM(tmp_path) == []


def test_a_comparison_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", [1, 2, 3])
    assert ARM(tmp_path) == []


def test_a_directory_without_a_comparison_is_skipped(tmp_path):
    (tmp_path / "benchmarks" / "results" / "gates" / "r1").mkdir(parents=True)
    assert ARM(tmp_path) == []


def test_an_empty_root_passes(tmp_path):
    assert ARM(tmp_path) == []


def test_a_root_without_a_gates_tree_passes(tmp_path):
    (tmp_path / "elsewhere").mkdir()
    assert ARM(tmp_path) == []


def test_the_worktree_passes_the_arm():
    assert ARM(ROOT) == []
