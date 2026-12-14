"""A131: the agreement a row is refused on must be its own cases' tokens."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

CASES = [{"id": "acc-01", "expected_token_ids": [1, 2, 3, 4],
          "actual_token_ids": [1, 2, 3, 9]},
         {"id": "acc-02", "expected_token_ids": [5, 6],
          "actual_token_ids": [5, 6]}]


def _repo(tmp_path, payload=None):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    gates = repo / "benchmarks" / "results" / "gates"
    gates.mkdir(parents=True)
    d = gates / "001000"
    d.mkdir(parents=True)
    body = {"token_agreement": 5 / 6, "cases": CASES}
    if payload is not None:
        body = payload
    (d / "accuracy.json").write_text(json.dumps(body), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_token_agreement(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_ratio_that_follows_from_the_ids_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_ratio_that_is_not_the_ids_ratio_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"token_agreement": 1.0, "cases": CASES}))
    assert len(rep) == 1
    assert "A131-token-agreement" in rep[0]["check"]
    assert "5 of 6" in rep[0]["msg"]
    assert counts == [1, 0, 1]


def test_the_longer_list_sets_the_width_like_the_producer(tmp_path):
    # check_accuracy.py sums total_tokens += max(len(expected), len(actual)) and
    # takes matches over zip, so a truncated answer is 2/3, never 2/2.
    cases = [{"expected_token_ids": [1, 2, 3], "actual_token_ids": [1, 2]}]
    rep, counts = _scan(_repo(tmp_path, {"token_agreement": 2 / 3, "cases": cases}))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_forged_ratio_on_a_truncated_answer_is_refused(tmp_path):
    cases = [{"expected_token_ids": [1, 2, 3], "actual_token_ids": [1, 2]}]
    rep, counts = _scan(_repo(tmp_path, {"token_agreement": 1.0, "cases": cases}))
    assert len(rep) == 1
    assert "A131-token-agreement" in rep[0]["check"]
    assert "2 of 3" in rep[0]["msg"]
    assert counts == [1, 0, 1]


def test_an_over_long_answer_is_refused_symmetrically(tmp_path):
    cases = [{"expected_token_ids": [1, 2], "actual_token_ids": [1, 2, 3, 4]}]
    rep, counts = _scan(_repo(tmp_path, {"token_agreement": 1.0, "cases": cases}))
    assert len(rep) == 1
    assert "2 of 4" in rep[0]["msg"]
    assert counts == [1, 0, 1]


def test_cases_without_ids_are_skipped(tmp_path):
    cases = [{"id": "acc-03", "exact": True}]
    rep, counts = _scan(_repo(tmp_path, {"token_agreement": 0.5, "cases": cases}))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_non_numeric_ratio_makes_no_claim(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"token_agreement": "0.833", "cases": CASES}))
    assert rep == []
    assert counts == [0, 0, 0]


def test_no_cases_makes_no_claim(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"token_agreement": 1.0, "cases": []}))
    assert rep == []
    assert counts == [0, 0, 0]


def test_an_unreadable_accuracy_file_is_skipped(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "results" / "gates" / "001000"
     / "accuracy.json").write_text("{nope", encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_perfect_run_at_one_is_clean(tmp_path):
    cases = [{"expected_token_ids": [7], "actual_token_ids": [7]}]
    rep, counts = _scan(_repo(tmp_path, {"token_agreement": 1.0, "cases": cases}))
    assert rep == []
    assert counts == [1, 1, 0]
