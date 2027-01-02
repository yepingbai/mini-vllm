"""Tests for the arm that makes a no_gate receipt echo its row's perf_index."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_receipt_perf_index_is_the_rows_unbound"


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


def _tree(tmp_path: Path, run: str = "111111", row=None, receipt=None) -> Path:
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    if row is not None:
        (ledger / f"{run}.json").write_text(json.dumps(row), encoding="utf-8")
    if receipt is not None:
        (gate / "no_gate.json").write_text(json.dumps(receipt), encoding="utf-8")
    return tmp_path


def _row(**kw):
    base = {"run_id": "111111", "gate_artifact": "benchmarks/results/gates/111111/no_gate.json",
            "perf_index": None}
    base.update(kw)
    return base


def test_both_null_is_silent(arm, tmp_path):
    root = _tree(tmp_path, row=_row(), receipt={"perf_index": None})
    assert arm(root) == []


def test_equal_numbers_are_silent(arm, tmp_path):
    root = _tree(tmp_path, row=_row(perf_index=1.0421), receipt={"perf_index": 1.0421})
    assert arm(root) == []


def test_a_receipt_number_the_row_does_not_file_is_named(arm, tmp_path):
    root = _tree(tmp_path, row=_row(), receipt={"perf_index": 1.0})
    found = arm(root)
    assert len(found) == 1
    assert found[0].startswith("111111:")
    assert "1.0" in found[0]


def test_the_message_prints_both_sides(arm, tmp_path):
    root = _tree(tmp_path, row=_row(perf_index=1.03), receipt={"perf_index": 1.05})
    found = arm(root)[0]
    assert "1.05" in found and "1.03" in found


def test_a_row_without_the_key_is_not_judged(arm, tmp_path):
    row = _row()
    row.pop("perf_index")
    root = _tree(tmp_path, row=row, receipt={"perf_index": 1.0})
    assert arm(root) == []


def test_a_receipt_without_the_key_is_not_judged(arm, tmp_path):
    root = _tree(tmp_path, row=_row(), receipt={"run_id": "111111"})
    assert arm(root) == []


def test_a_row_pointing_at_another_artifact_shape_is_not_judged(arm, tmp_path):
    root = _tree(tmp_path, row=_row(gate_artifact="benchmarks/results/gates/111111/comparison.json"),
                 receipt={"perf_index": 1.0})
    assert arm(root) == []


def test_a_row_without_a_gate_artifact_is_not_judged(arm, tmp_path):
    row = _row()
    row.pop("gate_artifact")
    root = _tree(tmp_path, row=row, receipt={"perf_index": 1.0})
    assert arm(root) == []


def test_a_missing_receipt_is_not_judged(arm, tmp_path):
    root = _tree(tmp_path, row=_row())
    assert arm(root) == []


def test_a_receipt_that_is_not_an_object_is_not_judged(arm, tmp_path):
    root = _tree(tmp_path, row=_row())
    (root / "benchmarks" / "results" / "gates" / "111111" / "no_gate.json").write_text("[]")
    assert arm(root) == []


def test_the_grandfathered_round_is_not_judged(arm, tmp_path):
    root = _tree(tmp_path, "234625", row=_row(run_id="234625"), receipt={"perf_index": 1.0})
    assert arm(root) == []


def test_two_disagreeing_rows_are_reported_in_run_order(arm, tmp_path):
    root = _tree(tmp_path, "222222", row=_row(run_id="222222"), receipt={"perf_index": 1.0})
    _tree(root, "111111", row=_row(), receipt={"perf_index": 1.0})
    found = arm(root)
    assert len(found) == 2
    assert found[0].startswith("111111:")
    assert found[1].startswith("222222:")


def test_a_zero_and_a_null_disagree(arm, tmp_path):
    root = _tree(tmp_path, row=_row(), receipt={"perf_index": 0})
    assert len(arm(root)) == 1


def test_integer_and_float_forms_of_one_value_agree(arm, tmp_path):
    root = _tree(tmp_path, row=_row(perf_index=1), receipt={"perf_index": 1.0})
    assert arm(root) == []


def test_a_missing_ledger_directory_is_silent(arm, tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "111111"
    gate.mkdir(parents=True)
    (gate / "no_gate.json").write_text('{"perf_index": 1.0}')
    assert arm(tmp_path) == []


def test_the_arm_is_wired_into_the_gate_list(arm):
    text = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    name = "bad_receipt_perf_index_is_the_rows"
    assert text.count(f"{name} = {ARM}(root)") == 1
    assert text.count(f'"; ".join({name})') == 1


def test_the_archive_is_green_under_this_arm(arm):
    assert arm(ROOT) == []
