"""A gate comparison numbers its rounds from one, without a gap."""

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

ARM = crs._a_comparison_numbers_its_rounds_in_order_unbound


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    if doc is not None:
        (d / "comparison.json").write_text(json.dumps(doc))


def _rounds(*labels):
    return {"rounds": [{"round": label} for label in labels]}


def test_rounds_numbered_from_one_in_order_pass(tmp_path):
    _write(tmp_path, "r1", _rounds(1, 2, 3, 4))
    assert ARM(tmp_path) == []


def test_rounds_starting_at_zero_break(tmp_path):
    _write(tmp_path, "r1", _rounds(0, 1, 2))
    bad = ARM(tmp_path)
    assert bad == ["r1: files round 0 at position 1, so its rounds are not numbered in order"]


def test_rounds_with_a_gap_break(tmp_path):
    _write(tmp_path, "r1", _rounds(1, 2, 4))
    assert ARM(tmp_path) == ["r1: files round 4 at position 3, so its rounds are not numbered in order"]


def test_rounds_out_of_order_break(tmp_path):
    _write(tmp_path, "r1", _rounds(1, 3, 2))
    assert ARM(tmp_path) == ["r1: files round 3 at position 2, so its rounds are not numbered in order"]


def test_only_the_first_misnumbered_round_is_reported(tmp_path):
    _write(tmp_path, "r1", _rounds(5, 6, 7))
    assert len(ARM(tmp_path)) == 1


def test_every_comparison_is_judged(tmp_path):
    _write(tmp_path, "a", _rounds(1, 2))
    _write(tmp_path, "b", _rounds(0, 2))
    _write(tmp_path, "c", _rounds(1, 5))
    bad = ARM(tmp_path)
    assert len(bad) == 2
    assert bad[0].startswith("b: ")
    assert bad[1].startswith("c: ")


def test_a_single_round_numbered_one_passes(tmp_path):
    _write(tmp_path, "r1", _rounds(1))
    assert ARM(tmp_path) == []


def test_an_entry_without_a_label_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"rounds": [{"round": 1}, {"order": "ABBA"}, {"round": 3}]})
    assert ARM(tmp_path) == []


def test_a_boolean_label_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"rounds": [{"round": True}, {"round": 2}]})
    assert ARM(tmp_path) == []


def test_a_fractional_label_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"rounds": [{"round": 1.0}, {"round": 2}]})
    assert ARM(tmp_path) == []


def test_an_entry_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"rounds": [1, 2]})
    assert ARM(tmp_path) == []


def test_a_comparison_without_rounds_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"config": {"rounds": 4}})
    assert ARM(tmp_path) == []


def test_a_comparison_whose_rounds_is_not_a_list_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"rounds": 4})
    assert ARM(tmp_path) == []


def test_a_comparison_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", [1, 2, 3])
    assert ARM(tmp_path) == []


def test_a_directory_without_a_comparison_is_skipped(tmp_path):
    (tmp_path / "benchmarks" / "results" / "gates" / "r1").mkdir(parents=True)
    assert ARM(tmp_path) == []


def test_an_empty_root_passes(tmp_path):
    assert ARM(tmp_path) == []


def test_the_worktree_passes_the_arm():
    assert ARM(ROOT) == []
