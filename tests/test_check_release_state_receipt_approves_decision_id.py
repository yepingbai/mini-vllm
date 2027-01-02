"""A receipt approves the id the decision beside it approved."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._a_receipt_approves_the_id_the_decision_approved_unbound


def _gate(tmp_path, run):
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    return gate


def _pair(tmp_path, receipt="110516-p1", decided="110516-p1", run="110516", approved=None):
    gate = _gate(tmp_path, run)
    (gate / "no_gate.json").write_text(
        json.dumps({"cycle": run, "proposals": {"approved": receipt}}), encoding="utf-8"
    )
    block = {"id": decided} if approved is None else approved
    (gate / "proposals_decision.json").write_text(
        json.dumps({"cycle": run, "approved": block}), encoding="utf-8"
    )
    return tmp_path


def test_a_tree_without_gates_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_the_same_id_is_silent(tmp_path):
    assert ARM(_pair(tmp_path)) == []


def test_the_same_id_with_a_blank_pad_is_silent(tmp_path):
    assert ARM(_pair(tmp_path, receipt=" 110516-p1 ")) == []


def test_another_id_is_reported(tmp_path):
    assert len(ARM(_pair(tmp_path, decided="110516-p2"))) == 1


def test_the_break_names_the_round(tmp_path):
    assert "123456" in ARM(_pair(tmp_path, decided="110516-p2", run="123456"))[0]


def test_the_break_names_what_the_receipt_approves(tmp_path):
    assert "'110516-p1'" in ARM(_pair(tmp_path, decided="110516-p2"))[0]


def test_the_break_names_what_the_decision_approves(tmp_path):
    assert "'110516-p2'" in ARM(_pair(tmp_path, decided="110516-p2"))[0]


def test_a_lane_label_in_the_receipt_is_reported(tmp_path):
    assert len(ARM(_pair(tmp_path, receipt="lane8", decided="110516-lane8-x")))


def test_a_gate_directory_without_a_decision_is_skipped(tmp_path):
    gate = _gate(tmp_path, "110516")
    (gate / "no_gate.json").write_text(json.dumps({"proposals": {"approved": "a"}}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_receipt_without_a_proposals_block_is_skipped(tmp_path):
    gate = _gate(tmp_path, "110516")
    (gate / "no_gate.json").write_text(json.dumps({"cycle": "110516"}), encoding="utf-8")
    (gate / "proposals_decision.json").write_text(json.dumps({"approved": {"id": "a"}}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_blank_receipt_approval_is_skipped(tmp_path):
    assert ARM(_pair(tmp_path, receipt="   ", decided="110516-p2")) == []


def test_a_receipt_approval_that_is_not_text_is_skipped(tmp_path):
    gate = _gate(tmp_path, "110516")
    (gate / "no_gate.json").write_text(json.dumps({"proposals": {"approved": 3}}), encoding="utf-8")
    (gate / "proposals_decision.json").write_text(json.dumps({"approved": {"id": "a"}}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_none_approvals_are_not_judged(tmp_path):
    assert ARM(_pair(tmp_path, receipt="-none", decided="110516-p2")) == []


def test_a_decision_without_an_approved_object_is_skipped(tmp_path):
    gate = _gate(tmp_path, "110516")
    (gate / "no_gate.json").write_text(json.dumps({"proposals": {"approved": "a"}}), encoding="utf-8")
    (gate / "proposals_decision.json").write_text(json.dumps({"cycle": "110516"}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_decision_id_that_is_not_text_is_skipped(tmp_path):
    assert ARM(_pair(tmp_path, approved={"id": 5})) == []


def test_a_blank_decision_id_is_skipped(tmp_path):
    assert ARM(_pair(tmp_path, approved={"id": "  "})) == []


def test_an_unreadable_receipt_is_skipped(tmp_path):
    gate = _gate(tmp_path, "110516")
    (gate / "no_gate.json").write_text("{not json", encoding="utf-8")
    (gate / "proposals_decision.json").write_text(json.dumps({"approved": {"id": "a"}}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_an_unreadable_decision_is_skipped(tmp_path):
    gate = _gate(tmp_path, "110516")
    (gate / "no_gate.json").write_text(json.dumps({"proposals": {"approved": "a"}}), encoding="utf-8")
    (gate / "proposals_decision.json").write_text("{not json", encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_grandfathered_round_is_silent(tmp_path):
    assert ARM(_pair(tmp_path, receipt="lane8", decided="143901-lane8-x", run="143901")) == []
