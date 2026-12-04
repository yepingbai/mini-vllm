"""A137: the branch an accuracy artifact ran on must be its row's branch."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

BRANCH = "bench-dev-improved-001000-agent1"


def _repo(tmp_path, artifact_branch=BRANCH, row_branch=BRANCH, accuracy=True):
    repo = tmp_path / "repo"
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    gates = repo / "benchmarks" / "results" / "gates"
    gates.mkdir(parents=True)
    d = gates / "001000"
    d.mkdir(parents=True)
    if accuracy:
        payload = {"git_branch": artifact_branch, "passed": True}
        (d / "accuracy.json").write_text(json.dumps(payload), encoding="utf-8")
    (ledger / "001000.json").write_text(
        json.dumps({"run_id": "001000", "branch": row_branch}), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_accuracy_provenance(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_the_branch_the_row_names_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 1, 0]


def test_another_branch_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, artifact_branch="bench-dev-improved-000900-agent1"))
    assert len(rep) == 1
    assert "A137-accuracy-provenance" in rep[0]["check"]
    assert "000900" in rep[0]["msg"] and BRANCH in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_a_row_without_a_branch_makes_no_claim(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "ledger" / "001000.json").write_text(
        json.dumps({"run_id": "001000"}), encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_an_artifact_without_a_branch_makes_no_claim(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "results" / "gates" / "001000" / "accuracy.json").write_text(
        json.dumps({"passed": True}), encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_gate_dir_without_an_accuracy_file_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, accuracy=False))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_gate_dir_without_a_row_is_skipped(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "ledger" / "001000.json").unlink()
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_an_unreadable_accuracy_file_is_skipped(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "results" / "gates" / "001000"
     / "accuracy.json").write_text("{nope", encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_two_gate_dirs_are_counted_separately(tmp_path):
    repo = _repo(tmp_path)
    gates = repo / "benchmarks" / "results" / "gates"
    (gates / "002000").mkdir()
    (gates / "002000" / "accuracy.json").write_text(
        json.dumps({"git_branch": "other"}), encoding="utf-8")
    (repo / "benchmarks" / "ledger" / "002000.json").write_text(
        json.dumps({"run_id": "002000", "branch": BRANCH}), encoding="utf-8")
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert "002000" in rep[0]["msg"]
    assert counts == [2, 2, 1]
