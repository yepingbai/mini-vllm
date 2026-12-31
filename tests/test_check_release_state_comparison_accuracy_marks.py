"""A gate comparison's accuracy case marks the match its own tokens show."""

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

ARM = crs._a_comparison_accuracy_cases_mark_the_matches_they_file_unbound


def _write(root: Path, name: str, cases) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    (d / "comparison.json").write_text(json.dumps({"accuracy": {"cases": cases}}))


def _case(flag, actual, expected, mismatch=None):
    return {
        "id": "acc-01",
        "exact": flag,
        "actual_token_ids": actual,
        "expected_token_ids": expected,
        "first_mismatch": mismatch,
    }


def test_a_marked_match_passes(tmp_path):
    _write(tmp_path, "r1", [_case(True, [1, 2], [1, 2])])
    assert ARM(tmp_path) == []


def test_a_marked_mismatch_passes(tmp_path):
    _write(tmp_path, "r1", [_case(False, [1, 3], [1, 2], 1)])
    assert ARM(tmp_path) == []


def test_a_match_marked_exact_but_differing_breaks(tmp_path):
    _write(tmp_path, "r1", [_case(True, [1, 3], [1, 2])])
    assert ARM(tmp_path) == [
        "r1: accuracy entry acc-01 is marked exact where the tokens it got differ from the ones it expected"
    ]


def test_a_difference_marked_inexact_breaks(tmp_path):
    _write(tmp_path, "r1", [_case(False, [1, 2], [1, 2], 0)])
    assert ARM(tmp_path) == [
        "r1: accuracy entry acc-01 is marked inexact where the tokens it got are the ones it expected"
    ]


def test_a_marked_match_with_a_mismatch_index_breaks(tmp_path):
    _write(tmp_path, "r1", [_case(True, [1, 2], [1, 2], 0)])
    assert ARM(tmp_path) == [
        "r1: accuracy entry acc-01 is marked exact where it also files a first mismatch at 0"
    ]


def test_a_marked_mismatch_without_an_index_breaks(tmp_path):
    _write(tmp_path, "r1", [_case(False, [1, 3], [1, 2])])
    assert ARM(tmp_path) == [
        "r1: accuracy entry acc-01 is marked inexact where it files no first mismatch"
    ]


def test_an_entry_without_token_lists_still_checks_the_index(tmp_path):
    _write(tmp_path, "r1", [{"id": "acc-02", "exact": False, "first_mismatch": None}])
    assert len(ARM(tmp_path)) == 1


def test_an_entry_without_token_lists_and_a_marked_match_passes(tmp_path):
    _write(tmp_path, "r1", [{"id": "acc-02", "exact": True, "first_mismatch": None}])
    assert ARM(tmp_path) == []


def test_an_entry_without_an_exact_flag_is_skipped(tmp_path):
    _write(tmp_path, "r1", [{"id": "acc-03", "actual_token_ids": [1], "expected_token_ids": [2]}])
    assert ARM(tmp_path) == []


def test_an_exact_flag_that_is_a_string_is_skipped(tmp_path):
    _write(tmp_path, "r1", [{"id": "acc-04", "exact": "yes", "first_mismatch": 0}])
    assert ARM(tmp_path) == []


def test_an_entry_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", ["x"])
    assert ARM(tmp_path) == []


def test_an_entry_without_an_id_is_named_with_a_question_mark(tmp_path):
    _write(tmp_path, "r1", [{"exact": True, "actual_token_ids": [1], "expected_token_ids": [2]}])
    assert "accuracy entry ?" in ARM(tmp_path)[0]


def test_an_entry_with_a_non_string_id_is_named_with_a_question_mark(tmp_path):
    _write(tmp_path, "r1", [{"id": 7, "exact": True, "actual_token_ids": [1], "expected_token_ids": [2]}])
    assert "accuracy entry ?" in ARM(tmp_path)[0]


def test_a_comparison_without_an_accuracy_block_is_skipped(tmp_path):
    d = tmp_path / "benchmarks" / "results" / "gates" / "r1"
    d.mkdir(parents=True)
    (d / "comparison.json").write_text(json.dumps({"metrics": {}}))
    assert ARM(tmp_path) == []


def test_an_accuracy_block_without_a_case_list_is_skipped(tmp_path):
    d = tmp_path / "benchmarks" / "results" / "gates" / "r1"
    d.mkdir(parents=True)
    (d / "comparison.json").write_text(json.dumps({"accuracy": {"exact": 1}}))
    assert ARM(tmp_path) == []


def test_a_comparison_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", [])
    d = tmp_path / "benchmarks" / "results" / "gates" / "r1"
    (d / "comparison.json").write_text(json.dumps([1, 2]))
    assert ARM(tmp_path) == []


def test_a_tree_without_a_gates_directory_passes(tmp_path):
    assert ARM(tmp_path) == []
