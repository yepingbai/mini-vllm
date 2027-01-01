"""A receipt's approved id is one its own filing lists."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._a_receipt_approves_an_id_its_own_filing_lists_unbound


def _round(tmp_path, run, receipt):
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "no_gate.json").write_text(json.dumps(receipt, ensure_ascii=False), encoding="utf-8")
    return tmp_path


def _receipt(approved, filed):
    return {"proposals": {"approved": approved, "filed": filed}}


def test_a_tree_without_gates_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_a_receipt_that_approves_a_filed_id_is_silent(tmp_path):
    assert ARM(_round(tmp_path, "072606", _receipt("072606-p1", ["072606-p1"]))) == []


def test_an_approval_among_three_filed_ids_is_silent(tmp_path):
    assert ARM(_round(tmp_path, "072606", _receipt("072606-p2", ["072606-p1", "072606-p2", "072606-p3"]))) == []


def test_an_approval_its_filing_does_not_list_is_reported(tmp_path):
    assert len(ARM(_round(tmp_path, "072606", _receipt("072606-p1", ["w1", "w2", "w3"])))) == 1


def test_the_break_names_the_approved_id(tmp_path):
    assert "'072606-p1'" in ARM(_round(tmp_path, "072606", _receipt("072606-p1", ["w1"])))[0]


def test_the_break_names_the_receipt_that_files_it(tmp_path):
    assert "gates/123456/no_gate.json" in ARM(_round(tmp_path, "123456", _receipt("a", ["b"])))[0]


def test_a_grandfathered_run_is_skipped(tmp_path):
    assert ARM(_round(tmp_path, "134302", _receipt("134302-run-tree-sha", ["w1"]))) == []


def test_every_grandfathered_run_is_skipped(tmp_path):
    for run in sorted(check_release_state.RECEIPT_FILED_APPROVAL_GRANDFATHERED):
        assert ARM(_round(tmp_path / run, run, _receipt(f"{run}-p1", ["w1"]))) == []


def test_a_receipt_without_a_proposals_block_is_skipped(tmp_path):
    assert ARM(_round(tmp_path, "072606", {"run_id": "072606"})) == []


def test_a_proposals_block_that_is_not_an_object_is_skipped(tmp_path):
    assert ARM(_round(tmp_path, "072606", {"proposals": []})) == []


def test_a_receipt_without_an_approval_is_skipped(tmp_path):
    assert ARM(_round(tmp_path, "072606", {"proposals": {"filed": ["072606-p1"]}})) == []


def test_an_empty_approval_is_skipped(tmp_path):
    assert ARM(_round(tmp_path, "072606", _receipt("", ["072606-p1"]))) == []


def test_a_blank_approval_is_skipped(tmp_path):
    assert ARM(_round(tmp_path, "072606", _receipt("   ", ["072606-p1"]))) == []


def test_a_negative_approval_is_skipped(tmp_path):
    assert ARM(_round(tmp_path, "072606", _receipt("-none", ["072606-p1"]))) == []


def test_a_non_string_approval_is_skipped(tmp_path):
    assert ARM(_round(tmp_path, "072606", _receipt(7, ["072606-p1"]))) == []


def test_a_receipt_without_a_filing_is_skipped(tmp_path):
    assert ARM(_round(tmp_path, "072606", {"proposals": {"approved": "072606-p1"}})) == []


def test_an_empty_filing_is_skipped(tmp_path):
    assert ARM(_round(tmp_path, "072606", _receipt("072606-p1", []))) == []


def test_a_filing_of_non_strings_is_skipped(tmp_path):
    assert ARM(_round(tmp_path, "072606", _receipt("072606-p1", [1, 2]))) == []


def test_a_filing_of_mixed_shapes_is_skipped(tmp_path):
    assert ARM(_round(tmp_path, "072606", _receipt("072606-p1", ["072606-p1", 3]))) == []
