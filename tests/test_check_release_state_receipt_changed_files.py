"""Tests for the arm that keeps a receipt's diff the row's diff."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_receipt_changed_files_are_the_rows_unbound"
FILES = ["scripts/check_release_state.py", "tests/test_thing.py"]


def _module():
    spec = importlib.util.spec_from_file_location(
        "release_state_under_test", ROOT / "scripts" / "check_release_state.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def arm():
    return getattr(_module(), ARM)


def _row(**kw):
    base = {"run_id": "111111", "changed_files": list(FILES)}
    base.update(kw)
    return base


def _receipt(**kw):
    base = {"run_id": "111111", "kind": "no_gate", "changed_files": list(FILES)}
    base.update(kw)
    return base


def _tree(tmp_path: Path, run: str = "111111", row=None, receipt=None,
          receipt_name: str = "no_gate.json") -> Path:
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    if row is not None:
        (ledger / f"{run}.json").write_text(json.dumps(row), encoding="utf-8")
    if receipt is not None:
        (gate / receipt_name).write_text(json.dumps(receipt), encoding="utf-8")
    return tmp_path


def test_the_same_list_is_silent(arm, tmp_path):
    assert arm(_tree(tmp_path, row=_row(), receipt=_receipt())) == []


def test_a_different_order_is_silent(arm, tmp_path):
    assert arm(_tree(tmp_path, row=_row(), receipt=_receipt(changed_files=list(reversed(FILES))))) == []


def test_a_receipt_only_file_breaks(arm, tmp_path):
    root = _tree(tmp_path, row=_row(), receipt=_receipt(changed_files=FILES + ["extra.py"]))
    bad = arm(root)
    assert len(bad) == 1 and "111111" in bad[0]


def test_the_break_names_the_lopsided_file(arm, tmp_path):
    bad = arm(_tree(tmp_path, row=_row(), receipt=_receipt(changed_files=FILES + ["extra.py"])))[0]
    assert "extra.py" in bad


def test_a_row_only_file_breaks(arm, tmp_path):
    root = _tree(tmp_path, row=_row(changed_files=FILES + ["rowonly.py"]), receipt=_receipt())
    bad = arm(root)
    assert len(bad) == 1 and "rowonly.py" in bad[0]


def test_a_row_without_a_list_is_skipped(arm, tmp_path):
    row = _row()
    del row["changed_files"]
    assert arm(_tree(tmp_path, row=row, receipt=_receipt(changed_files=["extra.py"]))) == []


def test_a_row_list_of_non_strings_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, row=_row(changed_files=[1, 2]), receipt=_receipt())) == []


def test_a_tree_without_a_ledger_is_silent(arm, tmp_path):
    (tmp_path / "benchmarks").mkdir()
    assert arm(tmp_path) == []


def test_a_row_without_a_receipt_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, row=_row())) == []


def test_a_receipt_that_is_not_an_object_is_skipped(arm, tmp_path):
    root = _tree(tmp_path, row=_row())
    gate = root / "benchmarks" / "results" / "gates" / "111111"
    (gate / "no_gate.json").write_text("null", encoding="utf-8")
    assert arm(root) == []


def test_a_receipt_without_a_list_is_skipped(arm, tmp_path):
    receipt = _receipt()
    del receipt["changed_files"]
    assert arm(_tree(tmp_path, row=_row(), receipt=receipt)) == []


def test_an_empty_receipt_list_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, row=_row(), receipt=_receipt(changed_files=[]))) == []


def test_a_receipt_list_of_non_strings_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, row=_row(), receipt=_receipt(changed_files=[None]))) == []


def test_a_gate_receipt_is_read_like_a_no_gate_one(arm, tmp_path):
    root = _tree(tmp_path, row=_row(), receipt=_receipt(kind="gate", changed_files=["extra.py"]),
                 receipt_name="gate.json")
    bad = arm(root)
    assert len(bad) == 1 and "gate.json" in bad[0]


def test_a_grandfathered_round_is_silent(arm, tmp_path):
    run = "231113"
    root = _tree(tmp_path, run=run, row=_row(run_id=run), receipt=_receipt(changed_files=["extra.py"]))
    assert arm(root) == []


def test_the_grandfather_set_holds_the_measured_rounds(arm):
    assert _module().RECEIPT_CHANGED_FILES_GRANDFATHERED >= {"130444", "231113", "233002"}


def test_the_arm_is_wired_both_ways_and_carries_its_message(arm, tmp_path):
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert (
        "    bad_receipt_changed_files_are_the_rows = "
        "_receipt_changed_files_are_the_rows_unbound(root)\n"
    ) in source
    assert "a receipt and its row describe two diffs: " in source
    assert arm(_tree(tmp_path, row=_row(), receipt=_receipt())) == []
