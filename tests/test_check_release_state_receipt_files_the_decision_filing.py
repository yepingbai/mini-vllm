"""A receipt files the proposals the decision beside it files."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._a_receipt_files_the_proposals_the_decision_files_unbound


def _gate(tmp_path, run):
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    return gate


def _receipt(gate, filed, **block):
    doc = {"proposals": {"approved": filed[0] if filed else "-none", "filed": filed}}
    doc["proposals"].update(block)
    (gate / "no_gate.json").write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")


def _decision(gate, filed):
    (gate / "proposals_decision.json").write_text(
        json.dumps({"filed": filed, "approved_proposal": filed[0] if filed else "-none"}, ensure_ascii=False),
        encoding="utf-8",
    )


def _round(tmp_path, run="095505", receipt=("a",), decision=None):
    gate = _gate(tmp_path, run)
    _receipt(gate, list(receipt))
    _decision(gate, list(receipt) if decision is None else list(decision))
    return tmp_path


def test_a_tree_without_gates_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_the_same_ids_are_silent(tmp_path):
    assert ARM(_round(tmp_path)) == []


def test_the_same_ids_in_another_order_are_silent(tmp_path):
    assert ARM(_round(tmp_path, receipt=("a", "b"), decision=("b", "a"))) == []


def test_two_receipted_ids_are_silent(tmp_path):
    assert ARM(_round(tmp_path, receipt=("a", "b"))) == []


def test_a_receipt_id_the_decision_omits_is_reported(tmp_path):
    assert len(ARM(_round(tmp_path, receipt=("a", "b"), decision=("a",)))) == 1


def test_the_break_names_the_round(tmp_path):
    assert "123456" in ARM(_round(tmp_path, run="123456", receipt=("a", "b"), decision=("a",)))[0]


def test_the_break_names_the_id_the_receipt_files(tmp_path):
    assert "'b'" in ARM(_round(tmp_path, receipt=("a", "b"), decision=("a",)))[0]


def test_the_break_says_the_receipt_files_it(tmp_path):
    assert "files 'b'" in ARM(_round(tmp_path, receipt=("a", "b"), decision=("a",)))[0]


def test_a_decision_id_the_receipt_omits_is_reported(tmp_path):
    assert len(ARM(_round(tmp_path, receipt=("a",), decision=("a", "b")))) == 1


def test_the_break_says_the_receipt_omits_it(tmp_path):
    assert "omits 'b'" in ARM(_round(tmp_path, receipt=("a",), decision=("a", "b")))[0]


def test_both_directions_are_named_in_one_break(tmp_path):
    text = ARM(_round(tmp_path, receipt=("a", "b"), decision=("a", "c")))[0]
    assert "files 'b'" in text and "omits 'c'" in text


def test_two_divergences_are_one_break(tmp_path):
    assert len(ARM(_round(tmp_path, receipt=("a", "b"), decision=("a", "c")))) == 1


def test_a_gate_directory_without_a_decision_is_skipped(tmp_path):
    _receipt(_gate(tmp_path, "095505"), ["a"])
    assert ARM(tmp_path) == []


def test_a_receipt_without_a_proposals_block_is_skipped(tmp_path):
    gate = _gate(tmp_path, "095505")
    (gate / "no_gate.json").write_text(json.dumps({"cycle": "095505"}), encoding="utf-8")
    _decision(gate, ["a"])
    assert ARM(tmp_path) == []


def test_a_receipt_whose_filed_is_not_a_list_is_skipped(tmp_path):
    gate = _gate(tmp_path, "095505")
    (gate / "no_gate.json").write_text(
        json.dumps({"proposals": {"approved": "a", "filed": {"a": 1}}}), encoding="utf-8"
    )
    _decision(gate, ["a"])
    assert ARM(tmp_path) == []


def test_a_receipt_filed_entry_that_is_not_text_is_skipped(tmp_path):
    gate = _gate(tmp_path, "095505")
    _receipt(gate, ["a", 2])
    _decision(gate, ["a"])
    assert ARM(tmp_path) == []


def test_a_decision_filed_entry_that_is_not_text_is_skipped(tmp_path):
    gate = _gate(tmp_path, "095505")
    _receipt(gate, ["a"])
    _decision(gate, ["a", 2])
    assert ARM(tmp_path) == []


def test_an_unreadable_receipt_is_skipped(tmp_path):
    gate = _gate(tmp_path, "095505")
    (gate / "no_gate.json").write_text("{not json", encoding="utf-8")
    _decision(gate, ["a"])
    assert ARM(tmp_path) == []


def test_an_unreadable_decision_is_skipped(tmp_path):
    gate = _gate(tmp_path, "095505")
    _receipt(gate, ["a"])
    (gate / "proposals_decision.json").write_text("{not json", encoding="utf-8")
    assert ARM(tmp_path) == []
