"""A gate comparison's accuracy block sweeps every case of the golden set."""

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

ARM = crs._a_comparison_accuracy_files_every_case_of_the_golden_set_unbound

GOLDEN = {"accuracy_cases": [{"id": "acc-01"}, {"id": "acc-02"}, {"id": "acc-03"}]}


def _case(root: Path, name: str, ids, golden=GOLDEN) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    if golden is not None:
        path = root / "benchmarks" / "golden" / "golden.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(golden))
    doc = {"accuracy": {"cases": [{"id": cid} for cid in ids]}}
    (d / "comparison.json").write_text(json.dumps(doc))


def test_a_block_that_files_the_whole_golden_set_passes(tmp_path):
    _case(tmp_path, "r1", ["acc-01", "acc-02", "acc-03"])
    assert ARM(tmp_path) == []


def test_a_block_that_drops_a_case_breaks(tmp_path):
    _case(tmp_path, "r1", ["acc-01", "acc-02"])
    assert ARM(tmp_path) == [
        "r1: its accuracy block does not file golden case(s) acc-03"
    ]


def test_a_block_that_adds_a_case_breaks(tmp_path):
    _case(tmp_path, "r1", ["acc-01", "acc-02", "acc-03", "acc-04"])
    assert ARM(tmp_path) == [
        "r1: its accuracy block files case(s) the golden set does not hold: acc-04"
    ]


def test_a_block_that_drops_one_and_adds_one_breaks_twice(tmp_path):
    _case(tmp_path, "r1", ["acc-01", "acc-02", "acc-04"])
    assert ARM(tmp_path) == [
        "r1: its accuracy block does not file golden case(s) acc-03; "
        "files case(s) the golden set does not hold: acc-04"
    ]


def test_a_block_that_files_a_case_twice_breaks(tmp_path):
    _case(tmp_path, "r1", ["acc-01", "acc-01", "acc-02"])
    assert ARM(tmp_path) == [
        "r1: its accuracy block files a case id more than once; "
        "does not file golden case(s) acc-03"
    ]


def test_a_block_with_no_cases_is_skipped(tmp_path):
    _case(tmp_path, "r1", [])
    assert ARM(tmp_path) == []


def test_a_block_that_is_not_a_list_is_skipped(tmp_path):
    _case(tmp_path, "r1", [])
    path = tmp_path / "benchmarks" / "results" / "gates" / "r1" / "comparison.json"
    path.write_text(json.dumps({"accuracy": {"cases": "twelve"}}))
    assert ARM(tmp_path) == []


def test_an_entry_without_a_string_id_is_skipped(tmp_path):
    _case(tmp_path, "r1", [])
    path = tmp_path / "benchmarks" / "results" / "gates" / "r1" / "comparison.json"
    path.write_text(json.dumps({"accuracy": {"cases": [{"id": "acc-01"}, {"id": 2}]}}))
    assert ARM(tmp_path) == []


def test_an_accuracy_block_that_is_not_an_object_is_skipped(tmp_path):
    _case(tmp_path, "r1", [])
    path = tmp_path / "benchmarks" / "results" / "gates" / "r1" / "comparison.json"
    path.write_text(json.dumps({"accuracy": "ok"}))
    assert ARM(tmp_path) == []


def test_a_comparison_that_is_not_an_object_is_skipped(tmp_path):
    _case(tmp_path, "r1", [])
    path = tmp_path / "benchmarks" / "results" / "gates" / "r1" / "comparison.json"
    path.write_text(json.dumps(["x"]))
    assert ARM(tmp_path) == []


def test_a_tree_without_the_golden_file_passes(tmp_path):
    _case(tmp_path, "r1", ["acc-01"], golden=None)
    assert ARM(tmp_path) == []


def test_a_golden_file_that_is_not_an_object_passes(tmp_path):
    _case(tmp_path, "r1", ["acc-01"], golden=["x"])
    assert ARM(tmp_path) == []


def test_a_golden_file_without_cases_passes(tmp_path):
    _case(tmp_path, "r1", ["acc-01"], golden={})
    assert ARM(tmp_path) == []


def test_a_golden_case_without_a_string_id_passes(tmp_path):
    _case(tmp_path, "r1", ["acc-01"], golden={"accuracy_cases": [{"id": 1}]})
    assert ARM(tmp_path) == []


def test_two_comparisons_filing_the_whole_set_pass(tmp_path):
    _case(tmp_path, "r1", ["acc-01", "acc-02", "acc-03"])
    _case(tmp_path, "r2", ["acc-03", "acc-01", "acc-02"])
    assert ARM(tmp_path) == []


def test_only_the_offending_comparison_is_reported(tmp_path):
    _case(tmp_path, "r1", ["acc-01", "acc-02", "acc-03"])
    _case(tmp_path, "r2", ["acc-01"])
    found = ARM(tmp_path)
    assert len(found) == 1
    assert found[0].startswith("r2: ")


def test_a_tree_without_a_gates_directory_passes(tmp_path):
    assert ARM(tmp_path) == []
