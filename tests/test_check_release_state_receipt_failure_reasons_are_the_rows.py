"""Tests for the arm that makes a no_gate receipt echo its row's failure reasons."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_receipt_failure_reasons_are_the_rows_unbound"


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
    base = {
        "run_id": "111111",
        "gate_artifact": "benchmarks/results/gates/111111/no_gate.json",
        "failure_reasons": ["no_perf_claim"],
    }
    base.update(kw)
    return base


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


def test_equal_reason_lists_are_silent(arm, tmp_path):
    root = _tree(tmp_path, row=_row(), receipt={"failure_reasons": ["no_perf_claim"]})
    assert arm(root) == []


def test_two_equal_reasons_are_silent(arm, tmp_path):
    root = _tree(tmp_path, row=_row(failure_reasons=["a", "b"]), receipt={"failure_reasons": ["b", "a"]}.copy())
    root_ok = _tree(tmp_path, row=_row(failure_reasons=["a", "b"]), receipt={"failure_reasons": ["a", "b"]})
    assert arm(root_ok) == []


def test_reordered_reasons_disagree(arm, tmp_path):
    root = _tree(tmp_path, row=_row(failure_reasons=["a", "b"]), receipt={"failure_reasons": ["b", "a"]})
    assert len(arm(root)) == 1


def test_a_reason_the_row_does_not_file_is_named(arm, tmp_path):
    root = _tree(tmp_path, row=_row(), receipt={"failure_reasons": ["no_unread_variable"]})
    found = arm(root)
    assert len(found) == 1
    assert found[0].startswith("111111:")
    assert "no_unread_variable" in found[0]


def test_the_message_prints_both_lists(arm, tmp_path):
    root = _tree(tmp_path, row=_row(), receipt={"failure_reasons": ["x"]})
    found = arm(root)[0]
    assert "['x']" in found and "['no_perf_claim']" in found


def test_an_empty_receipt_list_against_a_stated_row_is_named(arm, tmp_path):
    root = _tree(tmp_path, row=_row(), receipt={"failure_reasons": []})
    assert len(arm(root)) == 1


def test_a_receipt_without_the_key_is_not_judged(arm, tmp_path):
    root = _tree(tmp_path, row=_row(), receipt={"run_id": "111111"})
    assert arm(root) == []


def test_a_row_without_the_key_is_not_judged(arm, tmp_path):
    row = _row()
    row.pop("failure_reasons")
    root = _tree(tmp_path, row=row, receipt={"failure_reasons": ["x"]})
    assert arm(root) == []


def test_a_non_list_receipt_value_is_not_judged(arm, tmp_path):
    root = _tree(tmp_path, row=_row(), receipt={"failure_reasons": "no_perf_claim"})
    assert arm(root) == []


def test_a_row_pointing_at_another_shape_is_not_judged(arm, tmp_path):
    root = _tree(tmp_path, row=_row(gate_artifact="benchmarks/results/gates/111111/comparison.json"),
                 receipt={"failure_reasons": ["x"]})
    assert arm(root) == []


def test_a_missing_receipt_is_not_judged(arm, tmp_path):
    assert arm(_tree(tmp_path, row=_row())) == []


def test_the_grandfathered_rounds_are_not_judged(arm, tmp_path):
    for run in ("000230", "160105", "234759"):
        root = _tree(tmp_path, run, row=_row(run_id=run), receipt={"failure_reasons": ["other"]})
        assert arm(root) == []


def test_two_disagreeing_rows_are_reported_in_run_order(arm, tmp_path):
    root = _tree(tmp_path, "222222", row=_row(run_id="222222"), receipt={"failure_reasons": ["y"]})
    _tree(root, "111111", row=_row(), receipt={"failure_reasons": ["x"]})
    found = arm(root)
    assert len(found) == 2
    assert found[0].startswith("111111:")
    assert found[1].startswith("222222:")


def test_a_missing_ledger_directory_is_silent(arm, tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "111111"
    gate.mkdir(parents=True)
    (gate / "no_gate.json").write_text('{"failure_reasons": ["x"]}')
    assert arm(tmp_path) == []


def test_the_arm_is_wired_into_the_gate_list(arm):
    text = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    name = "bad_receipt_failure_reasons_are_the_rows"
    assert text.count(f"{name} = {ARM}(root)") == 1
    assert text.count(f'"; ".join({name})') == 1


def test_the_grandfather_list_is_the_nine_measured_rounds(arm):
    mod = _module()
    assert mod.FAILURE_REASONS_ECHO_GRANDFATHERED == frozenset({
        "000230", "001654", "010934", "160105", "223016",
        "230430", "231859", "233326", "234759",
    })


def test_the_archive_is_green_under_this_arm(arm):
    assert arm(ROOT) == []
