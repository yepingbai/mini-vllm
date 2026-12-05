"""A162: the tree a comparison measured is the tree its ledger row names."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

CAND = {
    "repo": "/data/home/lucasbai/code/mini-vllm",
    "branch": "bench-dev-improved-001001-agent1",
    "sha": "a" * 40,
    "dirty": False,
}


class _Drop(object):
    pass


_DROP = _Drop()


def _repo(tmp_path, seen=None, named=None, sub="repo"):
    repo = tmp_path / sub
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    g = repo / "benchmarks" / "results" / "gates" / "001001"
    g.mkdir(parents=True)
    data = {"kind": "gate_comparison", "run_id": "001001", "passed": False}
    if seen is not _DROP:
        data["candidate"] = dict(CAND) if seen is None else seen
    row = {"kind": "gate", "run_id": "001001", "decision": "rejected"}
    if named is not _DROP:
        row["candidate"] = dict(CAND) if named is None else named
    (g / "comparison.json").write_text(json.dumps(data), encoding="utf-8")
    (ledger / "001001.json").write_text(json.dumps(row), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_candidate_identity(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_agreeing_candidates_are_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 3, 0]


def test_a_drifted_branch_is_reported(tmp_path):
    named = dict(CAND, branch="bench-dev-improved-001002-agent1")
    rep, counts = _scan(_repo(tmp_path, named=named))
    assert len(rep) == 1
    assert "A162-candidate-identity" in rep[0]["check"]
    assert "bench-dev-improved-001002-agent1" in rep[0]["msg"]
    assert counts == [1, 3, 1]


def test_a_drifted_repo_is_reported(tmp_path):
    seen = dict(CAND, repo="/tmp/mini-vllm-baseline-abc")
    rep, counts = _scan(_repo(tmp_path, seen=seen))
    assert len(rep) == 1
    assert counts == [1, 3, 1]


def test_a_drifted_sha_is_reported(tmp_path):
    named = dict(CAND, sha="b" * 40)
    rep, counts = _scan(_repo(tmp_path, named=named))
    assert len(rep) == 1
    assert "b" * 40 in rep[0]["msg"]
    assert counts == [1, 3, 1]


def test_two_drifted_fields_are_two_findings(tmp_path):
    named = dict(CAND, branch="other", sha="c" * 40)
    rep, counts = _scan(_repo(tmp_path, named=named))
    assert len(rep) == 2
    assert counts == [1, 3, 2]


def test_surrounding_space_is_not_drift(tmp_path):
    named = dict(CAND, branch="  " + CAND["branch"] + " ")
    rep, counts = _scan(_repo(tmp_path, seen=dict(CAND, branch=CAND["branch"] + "\n")))
    assert rep == []
    assert counts == [1, 3, 0]


def test_a_comparison_without_a_candidate_block_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, seen=_DROP))
    assert rep == []
    assert counts == [1, 0, 0]


def test_a_row_without_a_candidate_block_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, named=_DROP))
    assert rep == []
    assert counts == [1, 0, 0]


def test_a_gate_without_a_ledger_row_is_not_counted(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "ledger" / "001001.json").unlink()
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_the_finding_cites_the_candidate_block(tmp_path):
    named = dict(CAND, branch="other")
    rep, _ = _scan(_repo(tmp_path, named=named))
    assert rep[0]["path"].endswith("comparison.json")
    assert rep[0]["line"]
