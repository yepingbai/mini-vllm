"""A receipt's approved proposal is one the round's own proposal file holds."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._a_receipt_approves_a_proposal_its_round_filed_unbound


def _round(tmp_path, run, receipt, filing=None):
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "no_gate.json").write_text(json.dumps(receipt, ensure_ascii=False), encoding="utf-8")
    if filing is not None:
        (gate / "proposals.json").write_text(json.dumps(filing, ensure_ascii=False), encoding="utf-8")
    return tmp_path


def _filing(*ids):
    return {"run_id": "043108", "proposals": [{"id": i, "binds": 5, "breaks": 0} for i in ids]}


def _receipt(approved):
    return {"proposals": {"approved": approved, "filed": [approved]}}


def test_a_tree_without_gates_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_a_receipt_that_names_a_filed_proposal_is_silent(tmp_path):
    assert ARM(_round(tmp_path, "043108", _receipt("043108-p1"), _filing("043108-p1"))) == []


def test_two_receipts_that_name_filed_proposals_are_silent(tmp_path):
    _round(tmp_path, "043108", _receipt("043108-p1"), _filing("043108-p1"))
    _round(tmp_path, "040912", _receipt("040912-p1"), _filing("040912-p1", "040912-p2"))
    assert ARM(tmp_path) == []


def test_a_receipt_that_names_an_unfiled_id_is_reported(tmp_path):
    assert ARM(_round(tmp_path, "043108", _receipt("043108-p9"), _filing("043108-p1"))) != []


def test_the_break_names_the_id_the_receipt_approved(tmp_path):
    found = ARM(_round(tmp_path, "043108", _receipt("043108-p9"), _filing("043108-p1")))
    assert len(found) == 1 and "'043108-p9'" in found[0]


def test_the_break_names_the_receipt_that_files_it(tmp_path):
    found = ARM(_round(tmp_path, "043108", _receipt("043108-p9"), _filing("043108-p1")))
    assert "gates/043108/no_gate.json" in found[0]


def test_a_receipt_without_an_approval_is_skipped(tmp_path):
    assert ARM(_round(tmp_path, "043108", {"proposals": {"filed": ["043108-p1"]}}, _filing("043108-p1"))) == []


def test_an_empty_approval_is_skipped(tmp_path):
    assert ARM(_round(tmp_path, "043108", _receipt(""), _filing("043108-p1"))) == []


def test_a_negative_approval_is_skipped(tmp_path):
    assert ARM(_round(tmp_path, "043108", _receipt("-none"), _filing("043108-p1"))) == []


def test_a_non_string_approval_is_skipped(tmp_path):
    assert ARM(_round(tmp_path, "043108", {"proposals": {"approved": 7}}, _filing("043108-p1"))) == []


def test_a_receipt_without_a_proposals_block_is_skipped(tmp_path):
    assert ARM(_round(tmp_path, "043108", {"passed": False}, _filing("043108-p1"))) == []


def test_a_receipt_without_a_proposal_file_is_skipped(tmp_path):
    assert ARM(_round(tmp_path, "043108", _receipt("043108-p9"))) == []


def test_a_proposal_file_that_is_not_an_object_is_skipped(tmp_path):
    assert ARM(_round(tmp_path, "043108", _receipt("043108-p9"), [{"id": "043108-p1"}])) == []


def test_a_proposal_whose_id_is_not_a_string_is_not_counted(tmp_path):
    filing = {"proposals": [{"id": 7}, {"id": "043108-p1"}]}
    assert ARM(_round(tmp_path, "043108", _receipt("043108-p9"), filing)) != []


def test_a_proposal_file_without_ids_is_skipped(tmp_path):
    assert ARM(_round(tmp_path, "043108", _receipt("043108-p9"), {"proposals": [{"binds": 5}]})) == []


def test_a_proposal_file_of_non_objects_is_skipped(tmp_path):
    assert ARM(_round(tmp_path, "043108", _receipt("043108-p9"), {"proposals": [1, 2]})) == []


def test_a_receipt_that_does_not_parse_is_skipped(tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "043108"
    gate.mkdir(parents=True)
    (gate / "no_gate.json").write_text("{not json", encoding="utf-8")
    assert ARM(tmp_path) == []


def test_only_the_stray_receipt_is_reported(tmp_path):
    _round(tmp_path, "043108", _receipt("043108-p1"), _filing("043108-p1"))
    _round(tmp_path, "040912", _receipt("040912-p9"), _filing("040912-p1"))
    found = ARM(tmp_path)
    assert len(found) == 1 and "040912" in found[0]


def test_a_receipt_naming_one_of_three_filed_ids_is_silent(tmp_path):
    filing = _filing("043108-p1", "043108-p2", "043108-p3")
    assert ARM(_round(tmp_path, "043108", _receipt("043108-p3"), filing)) == []
