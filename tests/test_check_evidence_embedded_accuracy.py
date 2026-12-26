"""A138: a gate's embedded accuracy report must be its sibling accuracy.json."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

REPORT = {"mode": "exact", "exact": 2, "total": 2, "token_agreement": 1.0,
          "invalid_token_ids": [], "passed": True,
          "git_commit": "a" * 40, "git_branch": "bench-dev-improved-001000-agent1",
          "model_sha256": "m", "golden_sha256": "g",
          "cases": [{"id": "acc-01", "exact": True, "first_mismatch": None},
                    {"id": "acc-02", "exact": False, "first_mismatch": 3}]}


def _repo(tmp_path, embedded=None, alone=None, write_alone=True):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    gates = repo / "benchmarks" / "results" / "gates"
    d = gates / "001000"
    d.mkdir(parents=True)
    (d / "comparison.json").write_text(
        json.dumps({"accuracy": REPORT if embedded is None else embedded}),
        encoding="utf-8")
    if write_alone:
        (d / "accuracy.json").write_text(
            json.dumps(REPORT if alone is None else alone), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_embedded_accuracy(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_an_identical_copy_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 14, 0]


def test_a_commit_that_differs_is_reported(tmp_path):
    alone = dict(REPORT, git_commit="b" * 40)
    rep, counts = _scan(_repo(tmp_path, alone=alone))
    assert len(rep) == 1
    assert "A138-embedded-accuracy" in rep[0]["check"]
    assert "git_commit" in rep[0]["msg"]
    assert counts == [1, 14, 1]


def test_a_case_flag_that_differs_is_reported(tmp_path):
    cases = [{"id": "acc-01", "exact": True, "first_mismatch": None},
             {"id": "acc-02", "exact": True, "first_mismatch": None}]
    rep, counts = _scan(_repo(tmp_path, alone=dict(REPORT, cases=cases)))
    assert len(rep) == 1
    assert "acc-02 exact" in rep[0]["msg"]
    assert counts == [1, 14, 2]


def test_a_first_mismatch_that_differs_is_reported(tmp_path):
    cases = [{"id": "acc-01", "exact": True, "first_mismatch": None},
             {"id": "acc-02", "exact": False, "first_mismatch": 5}]
    rep, counts = _scan(_repo(tmp_path, alone=dict(REPORT, cases=cases)))
    assert len(rep) == 1
    assert "acc-02 first_mismatch" in rep[0]["msg"]
    assert counts == [1, 14, 1]


def test_a_gate_without_an_embedded_report_makes_no_claim(tmp_path):
    rep, counts = _scan(_repo(tmp_path, embedded={}))
    assert rep == []
    assert counts == [1, 0, 0]


def test_a_gate_without_a_sibling_file_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, write_alone=False))
    assert rep == []
    assert counts == [0, 0, 0]


def test_cases_only_in_one_copy_are_not_compared(tmp_path):
    cases = [{"id": "acc-01", "exact": True, "first_mismatch": None}]
    rep, counts = _scan(_repo(tmp_path, alone=dict(REPORT, cases=cases)))
    assert rep == []
    assert counts == [1, 12, 0]


def test_an_unreadable_sibling_is_skipped(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "results" / "gates" / "001000"
     / "accuracy.json").write_text("{nope", encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]
