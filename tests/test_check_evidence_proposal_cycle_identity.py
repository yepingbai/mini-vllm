"""A176: a worker's proposal must name the cycle whose directory holds it."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _repo(tmp_path, files=None):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    for directory, entries in (files or {}).items():
        d = repo / ".orchestrator" / "proposals" / directory
        d.mkdir(parents=True)
        for name, data in entries.items():
            (d / name).write_text(json.dumps(data), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_proposal_cycle_identity(
        rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_filing_in_its_own_directory_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"001001": {"agent1.json": {"run_id": "001001"}}}))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_filing_under_another_number_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"001001": {"agent1.json": {"run_id": "002002"}}}))
    assert len(rep) == 1
    assert "A176-proposal-cycle-identity" in rep[0]["check"]
    assert "002002" in rep[0]["msg"]
    assert rep[0]["path"].endswith("001001/agent1.json")
    assert rep[0]["line"]
    assert counts == [1, 1, 1]


def test_a_round_suffix_round_trip_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"075002-r2": {"agent1.json": {"run_id": "075002-r2"}}}))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_suffixed_directory_holding_the_unsuffixed_id_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"075002-r2": {"agent1.json": {"run_id": "075002"}}}))
    assert len(rep) == 1
    assert counts == [1, 1, 1]


def test_a_numeric_cycle_counter_is_not_this_arms_claim(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"001001": {"agent1.json": {"run_id": 7}}}))
    assert rep == []
    assert counts == [1, 0, 0]


def test_a_timestamp_run_id_is_not_this_arms_claim(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"001001": {"agent1.json": {
        "run_id": "2025-08-10T08:10:01"}}}))
    assert rep == []
    assert counts == [1, 0, 0]


def test_a_filing_without_a_run_id_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"001001": {"agent1.json": {"title": "an idea"}}}))
    assert rep == []
    assert counts == [1, 0, 0]


def test_every_filing_of_a_cycle_is_read(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"001001": {
        "agent1.json": {"run_id": "001001"},
        "w2.json": {"run_id": "001001"},
        "w3.json": {"run_id": "003003"}}}))
    assert len(rep) == 1
    assert rep[0]["path"].endswith("w3.json")
    assert counts == [1, 3, 1]


def test_two_misfiled_proposals_are_one_finding(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"001001": {
        "w1.json": {"run_id": "002002"},
        "w2.json": {"run_id": "003003"}}}))
    assert len(rep) == 1
    assert counts == [1, 2, 2]


def test_the_tl_directory_is_not_a_cycle_directory(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"tl": {"001001.json": {"run_id": "004004"}}}))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_cycle_directory_with_no_filing_is_counted_but_not_accused(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"001001": {}}))
    assert rep == []
    assert counts == [1, 0, 0]


def test_a_repository_without_the_proposals_tree_is_skipped(tmp_path):
    repo = _repo(tmp_path)
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]
