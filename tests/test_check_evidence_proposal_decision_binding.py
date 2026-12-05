"""A108: the proposal a gate dir reports approved must be the row's proposal."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

CYCLE = "210001"


def _repo(tmp_path, approved="210001-arm", filed=("210001-arm",), pid="210001-arm", cycle=CYCLE):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    (repo / "benchmarks" / "results" / "gates" / cycle).mkdir(parents=True)
    art = {"cycle": cycle, "kind": "no_gate", "decision": "rejected",
           "proposals": {"filed": list(filed), "approved": approved}}
    (repo / "benchmarks" / "results" / "gates" / cycle / "proposals_decision.json").write_text(
        json.dumps(art), encoding="utf-8")
    row = {"run_id": cycle, "decision": "rejected", "proposal_id": pid}
    (repo / "benchmarks" / "ledger" / (cycle + ".json")).write_text(json.dumps(row), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_proposal_decision_binding(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_decision_its_own_row_confirms_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [2, 2, 0]


def test_an_approved_id_the_filing_record_never_listed_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, filed=("210001-other",)))
    assert len(rep) == 1
    assert "never lists it" in rep[0]["msg"]
    assert counts == [2, 1, 1]


def test_a_row_filing_a_different_proposal_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, pid="210001-other"))
    assert len(rep) == 1
    assert "files proposal_id '210001-other'" in rep[0]["msg"]
    assert counts == [2, 1, 1]


def test_an_artifact_from_the_older_format_is_skipped(tmp_path):
    repo = _repo(tmp_path)
    art = {"cycle": CYCLE, "decision": "rejected"}
    (repo / "benchmarks" / "results" / "gates" / CYCLE / "proposals_decision.json").write_text(
        json.dumps(art), encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_dir_without_a_ledger_row_is_not_an_error(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "ledger" / (CYCLE + ".json")).unlink()
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_filed_list_that_is_empty_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, filed=()))
    assert len(rep) == 1
    assert "empty" in rep[0]["msg"]
    assert counts == [2, 1, 1]


def test_the_cycle_falls_back_to_the_directory_name(tmp_path):
    repo = _repo(tmp_path)
    art = {"proposals": {"filed": ["210001-arm"], "approved": "210001-arm"}}
    (repo / "benchmarks" / "results" / "gates" / CYCLE / "proposals_decision.json").write_text(
        json.dumps(art), encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [2, 2, 0]


def test_a_tree_without_the_gate_dirs_is_not_an_error(tmp_path):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]
