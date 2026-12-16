"""A322 -- a row's cited tl_approval must be filed in its proposals.json."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce

CYCLE = "322001"


def _repo(tmp_path, approval=f"APPROVED:{CYCLE}-arm", filing=None, decision="rejected",
          row_cycle=None, write_row=True):
    root = tmp_path / "repo"
    (root / "benchmarks" / "ledger").mkdir(parents=True)
    gdir = root / "benchmarks" / "results" / "gates" / (row_cycle or CYCLE)
    gdir.mkdir(parents=True)
    if filing is not None:
        (gdir / "proposals.json").write_text(json.dumps(filing), encoding="utf-8")
    if write_row:
        row = {"run_id": row_cycle or CYCLE, "decision": decision,
               "proposal_id": f"{CYCLE}-arm", "tl_approval": approval}
        (root / "benchmarks" / "ledger" / f"{row_cycle or CYCLE}.json").write_text(
            json.dumps(row), encoding="utf-8")
    return root


def _scan(root):
    rep, counts = [], []
    ce.check_ledger_proposal_filing(rep, [str(root / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_list_of_ids_binds(tmp_path):
    rep, counts = _scan(_repo(tmp_path, filing=[f"{CYCLE}-arm"]))
    assert rep == []
    assert counts == [1, 1, 1, 0]


def test_a_list_of_objects_binds_on_id(tmp_path):
    filing = [{"id": f"{CYCLE}-arm", "lane": "scheduling"}]
    rep, counts = _scan(_repo(tmp_path, filing=filing))
    assert rep == []
    assert counts == [1, 1, 1, 0]


def test_a_list_of_objects_binds_on_proposal_id(tmp_path):
    filing = [{"proposal_id": f"{CYCLE}-arm", "viable": True}]
    rep, counts = _scan(_repo(tmp_path, filing=filing))
    assert rep == []
    assert counts == [1, 1, 1, 0]


def test_a_lane_keyed_mapping_binds(tmp_path):
    filing = {"cycle": CYCLE,
              "lane-1": {"proposal_id": f"{CYCLE}-arm"},
              "lane-2": {"proposal_id": f"{CYCLE}-other"}}
    rep, counts = _scan(_repo(tmp_path, filing=filing))
    assert rep == []
    assert counts == [1, 1, 1, 0]


def test_an_accepted_row_citing_an_unfiled_id_is_an_error(tmp_path):
    rep, counts = _scan(_repo(tmp_path, filing=[f"{CYCLE}-other"], decision="accepted"))
    assert len(rep) == 1
    assert rep[0]["check"] == "A322-approval-unfiled"
    assert rep[0]["level"] == "ERROR"
    assert counts == [1, 1, 0, 1]


def test_a_rejected_row_citing_an_unfiled_id_warns(tmp_path):
    rep, counts = _scan(_repo(tmp_path, filing=[f"{CYCLE}-other"], decision="rejected"))
    assert len(rep) == 1
    assert rep[0]["level"] == "WARN"
    assert counts == [1, 1, 0, 1]


def test_the_message_names_the_cited_id_and_the_record(tmp_path):
    rep, _ = _scan(_repo(tmp_path,
                         approval=f"APPROVED:{CYCLE}-ghost",
                         filing=[f"{CYCLE}-arm"], decision="accepted"))
    assert f"{CYCLE}-ghost" in rep[0]["msg"]
    assert f"gates/{CYCLE}/proposals.json" in rep[0]["msg"]


def test_a_cycle_without_a_filing_record_is_counted_not_accused(tmp_path):
    rep, counts = _scan(_repo(tmp_path, filing=None, decision="accepted"))
    assert rep == []
    assert counts == [1, 0, 0, 0]


def test_an_approved_none_is_not_a_proposal(tmp_path):
    rep, counts = _scan(_repo(tmp_path, approval="APPROVED:none",
                              filing=[f"{CYCLE}-arm"]))
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_free_text_approvals_are_not_bound(tmp_path):
    for text in ("revive_215701_repeat", "NONE:no proposal filed", ""):
        root = _repo(tmp_path / text.replace(" ", "_").replace(":", "-"),
                     approval=text, filing=[f"{CYCLE}-arm"])
        rep, counts = _scan(root)
        assert rep == [], text
        assert counts == [0, 0, 0, 0], text


def test_the_cycle_falls_back_to_the_file_name(tmp_path):
    root = _repo(tmp_path, filing=[f"{CYCLE}-arm"])
    row = {"decision": "accepted", "tl_approval": f"APPROVED:{CYCLE}-arm"}
    (root / "benchmarks" / "ledger" / f"{CYCLE}.json").write_text(
        json.dumps(row), encoding="utf-8")
    rep, counts = _scan(root)
    assert rep == []
    assert counts == [1, 1, 1, 0]


def test_counters_are_zeroed_before_the_scan(tmp_path):
    rep = []
    counts = [9, 9, 9, 9]
    ce.check_ledger_proposal_filing(rep, [str(tmp_path)], counts)
    assert counts == [0, 0, 0, 0]
    assert rep == []


def test_an_unreadable_row_is_left_to_the_integrity_arm(tmp_path):
    root = _repo(tmp_path, filing=[f"{CYCLE}-arm"])
    (root / "benchmarks" / "ledger" / "999999.json").write_text("{not json", encoding="utf-8")
    rep, counts = _scan(root)
    assert rep == []
    assert counts == [1, 1, 1, 0]


def test_the_shipped_archive_names_every_approved_row(tmp_path):
    """The arm's own reading of this tree: bindable rows match, none fire."""
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    rep, counts = [], []
    ce.check_ledger_proposal_filing(
        rep, [os.path.join(repo, "benchmarks", "ledger")], counts)
    assert rep == []
    assert counts[0] > 0
    assert counts[1] == counts[2]
    assert counts[3] == 0
