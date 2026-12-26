"""A243 -- a row that ran no timed path must pin its index at parity.

``timed_path_untouched`` and ``perf_index`` sit in the same record and were never set
against each other: a release-safety row may swear no engine file moved and still
publish an index no comparison produced. The arm requires every row that makes the
claim to pin the index at exactly 1.0.
"""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _gate(tmp_path, name="203001-r2", body=None):
    repo = tmp_path / "repo"
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / "ledger.jsonl").write_text("", encoding="utf-8")
    gdir = repo / "benchmarks" / "results" / "gates" / name
    gdir.mkdir(parents=True, exist_ok=True)
    if body is not None:
        (gdir / "no_gate.json").write_text(json.dumps(body), encoding="utf-8")
    return ledger


def _row(**kw):
    body = {"kind": "no_gate", "decision": "rejected", "perf_index": 1.0,
            "timed_path_untouched": True, "passed": False}
    body.update(kw)
    return body


def _scan(paths):
    rep, counts = [], []
    ce.check_no_gate_parity(rep, paths, counts)
    return rep, counts


def test_parity_row_closes(tmp_path):
    ledger = _gate(tmp_path, body=_row())
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [1, 1, 0]


def test_integer_one_is_parity(tmp_path):
    ledger = _gate(tmp_path, body=_row(perf_index=1))
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [1, 1, 0]


def test_measured_index_beside_the_claim_is_reported(tmp_path):
    ledger = _gate(tmp_path, body=_row(perf_index=1.03))
    rep, counts = _scan([str(ledger)])
    assert len(rep) == 1
    assert rep[0]["check"] == "A243-no-gate-parity"
    assert rep[0]["level"] == "WARN"
    assert "perf_index=1.03" in rep[0]["msg"]
    assert counts == [1, 0, 1]


def test_near_parity_is_not_parity(tmp_path):
    ledger = _gate(tmp_path, body=_row(perf_index=0.999997235957))
    rep, counts = _scan([str(ledger)])
    assert len(rep) == 1
    assert counts == [1, 0, 1]


def test_below_parity_is_reported(tmp_path):
    ledger = _gate(tmp_path, body=_row(perf_index=0.94))
    rep, counts = _scan([str(ledger)])
    assert len(rep) == 1
    assert counts == [1, 0, 1]


def test_row_without_the_claim_is_counted_apart(tmp_path):
    ledger = _gate(tmp_path, body=_row(timed_path_untouched=None))
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [0, 0, 0]


def test_measured_row_may_publish_its_index(tmp_path):
    ledger = _gate(tmp_path, body=_row(timed_path_untouched=False, perf_index=1.054))
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [0, 0, 0]


def test_false_claim_is_not_the_claim(tmp_path):
    ledger = _gate(tmp_path, body=_row(timed_path_untouched=False))
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [0, 0, 0]


def test_missing_index_makes_no_claim(tmp_path):
    ledger = _gate(tmp_path, body={"kind": "no_gate", "timed_path_untouched": True})
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [0, 0, 0]


def test_non_numeric_index_makes_no_claim(tmp_path):
    ledger = _gate(tmp_path, body=_row(perf_index="1.0"))
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [0, 0, 0]


def test_boolean_index_is_not_a_number(tmp_path):
    ledger = _gate(tmp_path, body=_row(perf_index=True))
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [0, 0, 0]


def test_unreadable_row_is_skipped(tmp_path):
    ledger = _gate(tmp_path, body=_row())
    bad = os.path.join(os.path.dirname(os.path.dirname(str(ledger))),
                       "benchmarks", "results", "gates", "203001-r2", "no_gate.json")
    with open(bad, "w", encoding="utf-8") as f:
        f.write("{not json")
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [0, 0, 0]


def test_tree_without_ledger_root_is_silent(tmp_path):
    rep, counts = _scan([str(tmp_path / "nowhere")])
    assert rep == []
    assert counts == [0, 0, 0]


def test_two_rows_are_counted_separately(tmp_path):
    ledger = _gate(tmp_path, name="203001-r2", body=_row())
    _gate(tmp_path, name="204557", body=_row(perf_index=1.031))
    rep, counts = _scan([str(ledger)])
    assert len(rep) == 1
    assert counts == [2, 1, 1]
