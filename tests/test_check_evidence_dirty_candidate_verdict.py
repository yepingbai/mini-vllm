"""A156: a comparison may not certify a tree it admits was modified."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

SHA = "d08285e8834eb86e0d463f4e636201243d5c4f8e"


def _repo(tmp_path, comparator=None, passed=False, sha=SHA, sub="repo"):
    repo = tmp_path / sub
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    g = repo / "benchmarks" / "results" / "gates" / "001001"
    g.mkdir(parents=True)
    data = {"kind": "gate", "run_id": "001001", "passed": passed}
    if comparator is not _DROP:
        cand = {"repo": "/tmp/repo", "branch": "bench-dev", "sha": sha}
        if comparator is not None:
            cand["dirty"] = comparator
        data["candidate"] = cand
    (g / "comparison.json").write_text(json.dumps(data), encoding="utf-8")
    return repo


class _Drop(object):
    pass


_DROP = _Drop()


def _scan(repo):
    rep, counts = [], []
    ce.check_dirty_candidate_verdict(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_clean_candidate_that_passes_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, comparator=False, passed=True))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_dirty_candidate_that_fails_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, comparator=True, passed=False))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_dirty_candidate_that_passes_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, comparator=True, passed=True))
    assert len(rep) == 1
    assert "A156-dirty-candidate-verdict" in rep[0]["check"]
    assert SHA in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_a_non_boolean_dirty_flag_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, comparator="yes", passed=True))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_null_dirty_flag_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, comparator=None, passed=True))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_file_without_a_candidate_block_is_not_read(tmp_path):
    rep, counts = _scan(_repo(tmp_path, comparator=_DROP, passed=True))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_passed_field_that_is_not_true_is_not_a_certificate(tmp_path):
    repo = _repo(tmp_path, comparator=True, passed="yes")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [1, 1, 0]


def test_only_the_certified_dirty_file_is_reported(tmp_path):
    repo = _repo(tmp_path, comparator=True, passed=True)
    g = repo / "benchmarks" / "results" / "gates" / "001002"
    g.mkdir(parents=True)
    (g / "comparison.json").write_text(json.dumps({
        "kind": "gate", "run_id": "001002", "passed": False,
        "candidate": {"repo": "/tmp/repo", "branch": "b", "sha": SHA, "dirty": True},
    }), encoding="utf-8")
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert "001001" in rep[0]["msg"]
    assert counts == [2, 2, 1]
