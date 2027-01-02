"""A177: the tests a proposal says it added must be the tests the suite gained."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _repo(tmp_path, suite=None, filings=None):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    gates = repo / "benchmarks" / "results" / "gates" / "001001"
    gates.mkdir(parents=True)
    if suite is not None:
        (gates / "pytest.json").write_text(json.dumps(suite), encoding="utf-8")
    d = repo / ".orchestrator" / "proposals" / "001001"
    d.mkdir(parents=True)
    for name, data in (filings or {}).items():
        (d / name).write_text(json.dumps(data), encoding="utf-8")
    return repo


def _suite(baseline=100, passed=112):
    return {"baseline": baseline, "passed": passed}


def _filing(stated=12):
    return {"run_id": "001001", "landed": {"commit": "abc1234", "tests_added": stated}}


def _scan(repo):
    rep, counts = [], []
    ce.check_proposal_tests_added(
        rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_truthful_test_count_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _suite(), {"agent1.json": _filing()}))
    assert rep == []
    assert counts == [1, 1, 0]


def test_an_overstated_count_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _suite(), {"agent1.json": _filing(20)}))
    assert len(rep) == 1
    assert "A177-proposal-tests-added" in rep[0]["check"]
    assert "tests_added=20" in rep[0]["msg"]
    assert "grew the suite by 12" in rep[0]["msg"]
    assert rep[0]["path"].endswith("001001/agent1.json")
    assert rep[0]["line"]
    assert counts == [1, 1, 1]


def test_an_understated_count_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _suite(), {"agent1.json": _filing(3)}))
    assert len(rep) == 1
    assert counts == [1, 1, 1]


def test_a_zero_count_against_a_grown_suite_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _suite(), {"agent1.json": _filing(0)}))
    assert len(rep) == 1
    assert counts == [1, 1, 1]


def test_a_suite_that_did_not_grow_matches_a_zero_count(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _suite(100, 100), {"agent1.json": _filing(0)}))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_proposal_without_a_landed_block_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _suite(), {"agent1.json": {"run_id": "001001"}}))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_non_integer_count_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _suite(), {"agent1.json": _filing("twelve")}))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_boolean_count_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _suite(), {"agent1.json": _filing(True)}))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_cycle_without_pytest_json_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, None, {"agent1.json": _filing(99)}))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_suite_missing_an_end_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"baseline": 100}, {"agent1.json": _filing(99)}))
    assert rep == []
    assert counts == [0, 0, 0]


def test_every_filing_of_a_cycle_is_read(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _suite(), {
        "agent1.json": _filing(),
        "w2.json": _filing(11)}))
    assert len(rep) == 1
    assert rep[0]["path"].endswith("w2.json")
    assert counts == [2, 2, 1]


def test_the_tl_directory_is_not_a_cycle(tmp_path):
    repo = _repo(tmp_path, _suite(), {"agent1.json": _filing()})
    tl = repo / ".orchestrator" / "proposals" / "tl"
    tl.mkdir(parents=True)
    (tl / "001001.json").write_text(json.dumps(_filing(99)), encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [1, 1, 0]
