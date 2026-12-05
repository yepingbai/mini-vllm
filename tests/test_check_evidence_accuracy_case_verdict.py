"""A238 -- a case row's verdict must match the two token lists it prints."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _cert(tmp_path, cycle, cases, name="accuracy.json"):
    gdir = tmp_path / "benchmarks" / "results" / "gates" / cycle
    gdir.mkdir(parents=True, exist_ok=True)
    (gdir / name).write_text(json.dumps({"kind": "accuracy", "cases": cases}), encoding="utf-8")
    return gdir


def _case(expected, actual, exact, first_mismatch=None, cid="acc-01"):
    return {
        "id": cid,
        "prompt": "The capital of France is",
        "expected_token_ids": expected,
        "actual_token_ids": actual,
        "exact": exact,
        "first_mismatch": first_mismatch,
    }


def _scan(tmp_path, ledger=True):
    if ledger:
        (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    rep = []
    counts = []
    ce.check_accuracy_case_verdict(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_an_exact_case_that_agrees_is_clean(tmp_path):
    _cert(tmp_path, "195001", [_case([1, 2, 13], [1, 2, 13], True)])
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 0, 0]


def test_an_inexact_case_with_the_right_index_is_clean(tmp_path):
    _cert(tmp_path, "195001", [_case([1, 2, 13], [1, 9, 13], False, 1)])
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 0, 0]


def test_two_different_lists_under_exact_true_warn(tmp_path):
    _cert(tmp_path, "195001", [_case([1, 2, 13], [1, 9, 13], True)])
    rep, counts = _scan(tmp_path)
    assert len(rep) == 1
    assert counts == [1, 0, 1, 0]
    assert rep[0]["level"] == "WARN"


def test_two_identical_lists_under_exact_false_warn(tmp_path):
    _cert(tmp_path, "195001", [_case([1, 2, 13], [1, 2, 13], False, 0)])
    rep, counts = _scan(tmp_path)
    assert len(rep) == 1
    assert counts == [1, 0, 1, 0]


def test_a_wrong_first_mismatch_index_warns(tmp_path):
    _cert(tmp_path, "195001", [_case([1, 2, 13], [1, 9, 13], False, 2)])
    rep, counts = _scan(tmp_path)
    assert len(rep) == 1
    assert counts == [1, 0, 0, 1]


def test_a_missing_first_mismatch_on_an_inexact_case_warns(tmp_path):
    _cert(tmp_path, "195001", [_case([1, 2, 13], [1, 9, 13], False, None)])
    rep, counts = _scan(tmp_path)
    assert len(rep) == 1
    assert counts == [1, 0, 0, 1]


def test_a_first_mismatch_on_an_exact_case_warns(tmp_path):
    _cert(tmp_path, "195001", [_case([1, 2, 13], [1, 2, 13], True, 0)])
    rep, counts = _scan(tmp_path)
    assert len(rep) == 1
    assert counts == [1, 0, 0, 1]


def test_a_prefix_of_the_other_list_counts_as_the_part_index(tmp_path):
    _cert(tmp_path, "195001", [_case([1, 2], [1, 2, 13], False, 2)])
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 0, 0]


def test_a_case_without_a_boolean_verdict_makes_no_claim(tmp_path):
    _cert(tmp_path, "195001", [{"id": "acc-01", "expected_token_ids": [1, 2], "actual_token_ids": [1, 9]}])
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_case_without_both_lists_makes_no_claim(tmp_path):
    _cert(tmp_path, "195001", [{"id": "acc-01", "expected_token_ids": [1, 2], "exact": False}])
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_certificate_without_a_case_list_is_silent(tmp_path):
    gdir = tmp_path / "benchmarks" / "results" / "gates" / "195001"
    gdir.mkdir(parents=True, exist_ok=True)
    (gdir / "accuracy.json").write_text(json.dumps({"kind": "accuracy", "exact": 12, "total": 12}), encoding="utf-8")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_second_certificate_beside_the_first_is_read_too(tmp_path):
    _cert(tmp_path, "195001", [_case([1, 2, 13], [1, 2, 13], True)])
    _cert(tmp_path, "195001", [_case([5, 6], [5, 7], True, 1)], name="accuracy-r2.json")
    rep, counts = _scan(tmp_path)
    assert len(rep) == 1
    assert counts == [2, 1, 1, 0]


def test_the_warning_names_the_certificate_the_case_and_the_index(tmp_path):
    _cert(tmp_path, "195001", [_case([1, 2, 13], [1, 9, 13], False, 2, cid="acc-07")])
    rep, _ = _scan(tmp_path)
    assert "accuracy.json" in rep[0]["msg"]
    assert "acc-07" in rep[0]["msg"]
    assert "index 1" in rep[0]["msg"]


def test_no_ledger_root_is_silent(tmp_path):
    _cert(tmp_path, "195001", [_case([1, 2, 13], [1, 9, 13], True)])
    rep = []
    counts = []
    ce.check_accuracy_case_verdict(rep, [str(tmp_path)], counts)
    assert rep == []
    assert counts == [0, 0, 0, 0]
