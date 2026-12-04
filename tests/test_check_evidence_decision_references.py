"""A111: the documents the gate decision rests on must resolve both ways."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

PACKET = "见 `ANALYSIS_CV_SPLIT_COST.md` 与 `PROPOSAL_GATE_CALIBRATION.md`。\n"
BALLOT = "选项见 `PROPOSAL_GATE_CALIBRATION.md`。\n"


def _repo(tmp_path, packet=PACKET, ballot=BALLOT, proposals=("GATE_CALIBRATION",)):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    (repo / "docs").mkdir()
    (repo / "docs" / "ANALYSIS_CV_SPLIT_COST.md").write_text("x\n", encoding="utf-8")
    (repo / "docs" / "DECISION_PACKET_GATE.md").write_text(packet, encoding="utf-8")
    (repo / "docs" / "BALLOT_GATE.md").write_text(ballot, encoding="utf-8")
    for name in proposals:
        (repo / "docs" / ("PROPOSAL_" + name + ".md")).write_text("x\n", encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_decision_references(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_the_references_that_resolve_are_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [4, 4, 0]


def test_a_packet_reference_no_file_carries_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, packet=PACKET + "见 `ANALYSIS_GONE.md`。\n"))
    assert len(rep) == 1
    assert "names ANALYSIS_GONE.md" in rep[0]["msg"]
    assert counts == [5, 4, 1]


def test_a_ballot_reference_no_file_carries_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, ballot="见 `PROPOSAL_GONE.md`。\n"))
    assert len(rep) == 1
    assert "BALLOT_GATE.md names PROPOSAL_GONE.md" in rep[0]["msg"]
    assert counts == [4, 3, 1]


def test_a_proposal_no_document_cites_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, proposals=("GATE_CALIBRATION", "ORPHAN")))
    assert len(rep) == 1
    assert "is cited by no other document" in rep[0]["msg"]
    assert counts == [5, 4, 1]


def test_a_proposal_cited_by_an_analysis_is_not_an_orphan(tmp_path):
    repo = _repo(tmp_path, proposals=("GATE_CALIBRATION", "CV_DECOMPOSITION"))
    (repo / "docs" / "ANALYSIS_CV_SPLIT_COST.md").write_text(
        "见 `PROPOSAL_CV_DECOMPOSITION.md`。\n", encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [5, 5, 0]


def test_a_document_citing_itself_does_not_excuse_a_proposal(tmp_path):
    repo = _repo(tmp_path, proposals=("GATE_CALIBRATION", "SELF"))
    (repo / "docs" / "PROPOSAL_SELF.md").write_text("见 `PROPOSAL_SELF.md`。\n", encoding="utf-8")
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert "PROPOSAL_SELF.md" in rep[0]["msg"]
    assert counts == [5, 4, 1]


def test_a_missing_decision_document_is_skipped(tmp_path):
    repo = _repo(tmp_path)
    (repo / "docs" / "BALLOT_GATE.md").unlink()
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [3, 3, 0]


def test_a_tree_without_the_ledger_is_not_an_error(tmp_path):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]
