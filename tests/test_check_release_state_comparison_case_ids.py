"""A gate comparison numbers its accuracy cases from one, in order, without gaps."""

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

ARM = crs._a_comparison_accuracy_cases_number_themselves_in_order_unbound


def _write(root: Path, name: str, doc) -> None:
    d = root / "benchmarks" / "results" / "gates" / name
    d.mkdir(parents=True)
    if doc is not None:
        (d / "comparison.json").write_text(json.dumps(doc))


def _doc(ids):
    return {"accuracy": {"cases": [{"id": i} for i in ids]}}


def test_cases_numbered_from_one_in_order_pass(tmp_path):
    _write(tmp_path, "r1", _doc(["acc-01", "acc-02", "acc-03"]))
    assert ARM(tmp_path) == []


def test_a_single_case_numbered_one_passes(tmp_path):
    _write(tmp_path, "r1", _doc(["acc-01"]))
    assert ARM(tmp_path) == []


def test_numbering_that_starts_at_zero_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(["acc-00", "acc-01"]))
    assert ARM(tmp_path) == [
        "r1: its accuracy block numbers its 2 cases ['acc-00', 'acc-01'] "
        "where they read acc-01..acc-02"
    ]


def test_a_repeated_number_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(["acc-01", "acc-01"]))
    assert len(ARM(tmp_path)) == 1


def test_a_skipped_number_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(["acc-01", "acc-03"]))
    assert len(ARM(tmp_path)) == 1


def test_cases_in_the_wrong_order_break(tmp_path):
    _write(tmp_path, "r1", _doc(["acc-02", "acc-01"]))
    assert len(ARM(tmp_path)) == 1


def test_a_single_digit_pad_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(["acc-1", "acc-2"]))
    assert len(ARM(tmp_path)) == 1


def test_a_prose_id_breaks(tmp_path):
    _write(tmp_path, "r1", _doc(["first case"]))
    assert len(ARM(tmp_path)) == 1


def test_a_comparison_without_an_accuracy_block_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"metrics": {}})
    assert ARM(tmp_path) == []


def test_an_accuracy_block_without_a_case_list_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"accuracy": {"total": 1}})
    assert ARM(tmp_path) == []


def test_an_empty_case_list_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"accuracy": {"cases": []}})
    assert ARM(tmp_path) == []


def test_a_case_list_that_is_not_a_list_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"accuracy": {"cases": {"id": "acc-01"}}})
    assert ARM(tmp_path) == []


def test_an_entry_without_an_id_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"accuracy": {"cases": [{"prompt": "x"}]}})
    assert ARM(tmp_path) == []


def test_an_id_that_is_not_a_string_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"accuracy": {"cases": [{"id": 1}]}})
    assert ARM(tmp_path) == []


def test_an_entry_that_is_not_an_object_is_skipped(tmp_path):
    _write(tmp_path, "r1", {"accuracy": {"cases": ["acc-01"]}})
    assert ARM(tmp_path) == []


def test_each_comparison_is_reported_by_its_directory(tmp_path):
    _write(tmp_path, "r1", _doc(["acc-01"]))
    _write(tmp_path, "r2", _doc(["acc-02"]))
    assert len(ARM(tmp_path)) == 1
    assert ARM(tmp_path)[0].startswith("r2: ")


def test_a_tree_without_a_gates_directory_passes(tmp_path):
    assert ARM(tmp_path) == []
