"""Tests for the arm that makes a receipt approve the proposal its decision approved."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_receipt_approves_the_proposal_its_decision_approved_unbound"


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


def _tree(tmp_path: Path, run: str = "111111", approved="111111-p1",
          stated="111111-p1", decision=True, receipt=True) -> Path:
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    if decision:
        (gate / "proposals_decision.json").write_text(
            json.dumps({"run_id": run,
                        "proposals": {"approved": approved, "filed": ["111111-p1"]}}),
            encoding="utf-8")
    if receipt:
        (gate / "no_gate.json").write_text(
            json.dumps({"run_id": run,
                        "proposals": {"approved": stated, "filed": ["111111-p1"]}}),
            encoding="utf-8")
    return tmp_path


def test_the_same_approval_is_silent(arm, tmp_path):
    assert arm(_tree(tmp_path)) == []


def test_a_gate_receipt_is_read_too(arm, tmp_path):
    root = _tree(tmp_path, receipt=False)
    gate = root / "benchmarks" / "results" / "gates" / "111111"
    (gate / "gate.json").write_text(
        json.dumps({"proposals": {"approved": "111111-p2"}}), encoding="utf-8")
    assert len(arm(root)) == 1


def test_a_different_approval_breaks(arm, tmp_path):
    assert len(arm(_tree(tmp_path, stated="111111-p2"))) == 1


def test_the_break_names_the_run(arm, tmp_path):
    assert "111111" in arm(_tree(tmp_path, stated="111111-p2"))[0]


def test_the_break_names_both_ids(arm, tmp_path):
    message = arm(_tree(tmp_path, stated="111111-p2"))[0]
    assert "111111-p2" in message and "111111-p1" in message


def test_a_receipt_without_an_approval_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, stated="")) == []


def test_a_non_string_receipt_approval_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, stated=["111111-p2"])) == []


def test_a_receipt_without_a_proposals_block_is_skipped(arm, tmp_path):
    root = _tree(tmp_path, receipt=False)
    gate = root / "benchmarks" / "results" / "gates" / "111111"
    (gate / "no_gate.json").write_text(json.dumps({"run_id": "111111"}), encoding="utf-8")
    assert arm(root) == []


def test_a_round_without_a_receipt_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, receipt=False)) == []


def test_a_round_without_a_decision_is_skipped(arm, tmp_path):
    root = _tree(tmp_path, decision=False)
    gate = root / "benchmarks" / "results" / "gates" / "111111"
    (gate / "proposals_decision.json").write_text(json.dumps({"run_id": "111111"}), encoding="utf-8")
    assert arm(root) == []


def test_a_decision_without_an_approval_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, approved="", stated="111111-p2")) == []


def test_a_non_string_decision_approval_is_skipped(arm, tmp_path):
    assert arm(_tree(tmp_path, approved={"id": "111111-p1"}, stated="111111-p2")) == []


def test_a_decision_that_is_not_an_object_is_skipped(arm, tmp_path):
    root = _tree(tmp_path, decision=False)
    gate = root / "benchmarks" / "results" / "gates" / "111111"
    (gate / "proposals_decision.json").write_text("null", encoding="utf-8")
    assert arm(root) == []


def test_a_tree_without_gates_is_silent(arm, tmp_path):
    (tmp_path / "benchmarks").mkdir()
    assert arm(tmp_path) == []


def test_every_archived_receipt_is_silent(arm):
    assert arm(ROOT) == []


def test_the_break_cites_the_first_receipt_only(arm, tmp_path):
    root = _tree(tmp_path, stated="111111-p2")
    gate = root / "benchmarks" / "results" / "gates" / "111111"
    (gate / "gate.json").write_text(
        json.dumps({"proposals": {"approved": "111111-p3"}}), encoding="utf-8")
    assert len(arm(root)) == 1


def test_the_arm_is_wired_both_ways_and_carries_its_message(arm, tmp_path):
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert (
        "    bad_receipt_approves_the_proposal_its_decision_approved = "
        "_receipt_approves_the_proposal_its_decision_approved_unbound(root)\n"
    ) in source
    assert "a receipt approves a proposal its decision did not: " in source
    assert arm(_tree(tmp_path)) == []
