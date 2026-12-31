"""A gate comparison's token agreement is the share of cases that matched."""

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

ARM = crs._a_comparison_accuracy_token_agreement_measures_the_matches_it_files_unbound


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    if doc is not None:
        (d / "comparison.json").write_text(json.dumps(doc))


def _doc(total, exact, agreement):
    return {"accuracy": {"total": total, "exact": exact, "token_agreement": agreement}}


def test_a_full_sweep_files_an_agreement_of_one(tmp_path):
    _write(tmp_path, "r1", _doc(12, 12, 1.0))
    assert ARM(tmp_path) == []


def test_a_partial_sweep_files_the_share_it_matched(tmp_path):
    _write(tmp_path, "r1", _doc(12, 9, 0.75))
    assert ARM(tmp_path) == []


def test_a_zero_case_run_files_an_agreement_outside_the_read(tmp_path):
    _write(tmp_path, "r1", _doc(0, 0, 0.0))
    assert ARM(tmp_path) == []


def test_an_agreement_above_the_share_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(12, 9, 1.0))
    assert ARM(tmp_path) == [
        "r1: its accuracy block files token_agreement=1.0 beside 9 exact of 12 cases"
    ]


def test_an_agreement_below_the_share_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(12, 12, 0.5))
    assert ARM(tmp_path) == [
        "r1: its accuracy block files token_agreement=0.5 beside 12 exact of 12 cases"
    ]


def test_a_single_case_miss_reported_as_a_full_sweep_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(2, 1, 1.0))
    assert len(ARM(tmp_path)) == 1


def test_an_integer_agreement_matching_the_share_passes(tmp_path):
    _write(tmp_path, "r1", _doc(2, 2, 1))
    assert ARM(tmp_path) == []


def test_an_integer_agreement_off_the_share_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(2, 2, 0))
    assert len(ARM(tmp_path)) == 1


def test_a_comparison_without_an_accuracy_block_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"metrics": {}})
    assert ARM(tmp_path) == []


def test_a_block_without_a_total_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"accuracy": {"exact": 1, "token_agreement": 0.0}})
    assert ARM(tmp_path) == []


def test_a_block_without_an_exact_count_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"accuracy": {"total": 1, "token_agreement": 0.0}})
    assert ARM(tmp_path) == []


def test_a_block_without_an_agreement_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"accuracy": {"total": 1, "exact": 0}})
    assert ARM(tmp_path) == []


def test_an_agreement_that_is_a_string_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"accuracy": {"total": 1, "exact": 0, "token_agreement": "0.0"}})
    assert ARM(tmp_path) == []


def test_an_agreement_that_is_a_bool_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"accuracy": {"total": 1, "exact": 0, "token_agreement": True}})
    assert ARM(tmp_path) == []


def test_a_total_that_is_zero_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"accuracy": {"total": 0, "exact": 0, "token_agreement": 1.0}})
    assert ARM(tmp_path) == []


def test_each_comparison_is_reported_by_its_directory(tmp_path):
    _write(tmp_path, "r1", _doc(2, 2, 1.0))
    _write(tmp_path, "r2", _doc(2, 1, 1.0))
    assert len(ARM(tmp_path)) == 1
    assert ARM(tmp_path)[0].startswith("r2: ")


def test_a_tree_without_a_gates_directory_passes(tmp_path):
    assert ARM(tmp_path) == []
