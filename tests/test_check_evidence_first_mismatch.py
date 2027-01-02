"""A136: a case's first_mismatch must be where its token vectors diverge."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

EXPECTED = [1, 2, 3, 4]
ACTUAL = [1, 2, 9, 4]


def _case(mismatch=2, expected=None, actual=None, ident="acc-01"):
    case = {"id": ident,
            "expected_token_ids": EXPECTED if expected is None else expected,
            "actual_token_ids": ACTUAL if actual is None else actual}
    if mismatch is not None:
        case["first_mismatch"] = mismatch
    return case


def _repo(tmp_path, cases=None):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    gates = repo / "benchmarks" / "results" / "gates"
    gates.mkdir(parents=True)
    d = gates / "001000"
    d.mkdir(parents=True)
    (d / "accuracy.json").write_text(
        json.dumps({"cases": [_case()] if cases is None else cases}), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_first_mismatch(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_an_index_that_matches_the_tokens_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 1, 0]


def test_an_index_pointing_at_the_wrong_token_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [_case(mismatch=3)]))
    assert len(rep) == 1
    assert "A136-first-mismatch" in rep[0]["check"]
    assert "acc-01" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_null_stays_null_when_the_vectors_agree(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [_case(mismatch=None)]))
    assert rep == []
    assert counts == [0, 0, 0]

    agreeing = {"id": "acc-01", "expected_token_ids": EXPECTED,
                "actual_token_ids": list(EXPECTED), "first_mismatch": None}
    rep, counts = _scan(_repo(tmp_path / "b", [agreeing]))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_truncated_answer_mismatches_at_the_shorter_length(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [_case(mismatch=2, actual=[1, 2])]))
    assert rep == []
    assert counts == [1, 1, 0]

    rep, counts = _scan(_repo(tmp_path / "b", [_case(mismatch=0, actual=[1, 2])]))
    assert len(rep) == 1
    assert counts == [1, 1, 1]


def test_a_case_without_an_index_makes_no_claim(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [_case(mismatch=None)]))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_case_without_vectors_is_skipped(tmp_path):
    case = {"id": "acc-01", "first_mismatch": 2}
    rep, counts = _scan(_repo(tmp_path, [case]))
    assert rep == []
    assert counts == [0, 0, 0]


def test_an_unreadable_accuracy_file_is_skipped(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "results" / "gates" / "001000"
     / "accuracy.json").write_text("{nope", encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_one_warning_per_file_naming_every_bad_case(tmp_path):
    cases = [_case(mismatch=3, ident="acc-01"), _case(mismatch=1, ident="acc-02")]
    rep, counts = _scan(_repo(tmp_path, cases))
    assert len(rep) == 1
    assert "acc-01" in rep[0]["msg"] and "acc-02" in rep[0]["msg"]
    assert counts == [2, 2, 2]
