"""A124: the proposal record and the no-gate row must record one decision."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

FIELD = {"cycle": "231001", "kind": "no_gate", "decision": "rejected",
         "branch": "bench-dev-improved-231001-agent1", "base_sha": "967ff92",
         "passed": False, "perf_index": 1.0, "b8_tok_s": 78.76,
         "main_touched": False}


def _repo(tmp_path, dirs=None):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    gates = repo / "benchmarks" / "results" / "gates"
    gates.mkdir(parents=True)
    for name, record_patch, row_patch in (dirs if dirs is not None
                                          else [("001000", {}, {})]):
        d = gates / name
        d.mkdir(parents=True)
        record = dict(FIELD, cycle=name)
        row = dict(FIELD, cycle=name)
        record.update(record_patch)
        row.update(row_patch)
        (d / "proposals_decision.json").write_text(json.dumps(record),
                                                   encoding="utf-8")
        (d / "no_gate.json").write_text(json.dumps(row), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_sibling_decision_agreement(
        rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_two_identical_records_are_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [9, 9, 0]


def test_a_row_that_flipped_the_decision_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [("001000", {}, {"decision": "accepted"})]))
    assert len(rep) == 1
    assert "A124-sibling-decision" in rep[0]["check"]
    assert "decision is 'rejected'" in rep[0]["msg"]
    assert counts == [9, 8, 1]


def test_a_row_that_retyped_perf_index_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [("001000", {}, {"perf_index": 1.05})]))
    assert len(rep) == 1
    assert "perf_index" in rep[0]["msg"]
    assert counts[2] == 1


def test_a_field_only_one_copy_carries_is_not_a_claim(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [("001000", {"extra": 1}, {})]))
    assert rep == []
    assert counts == [9, 9, 0]


def test_a_dir_with_only_the_row_makes_no_claim(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "results" / "gates" / "001000"
     / "proposals_decision.json").unlink()
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_an_unreadable_record_is_skipped(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "results" / "gates" / "001000"
     / "proposals_decision.json").write_text("{not json", encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_one_warning_per_directory_naming_every_field(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [
        ("001000", {}, {"decision": "accepted", "passed": True})]))
    assert len(rep) == 1
    assert "decision" in rep[0]["msg"] and "passed" in rep[0]["msg"]
    assert counts == [9, 7, 2]


def test_no_gate_directories_at_all(tmp_path):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]
