"""A132: a gate's failure reason must quote the gate's own numbers."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _repo(tmp_path, payload):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    gates = repo / "benchmarks" / "results" / "gates"
    gates.mkdir(parents=True)
    d = gates / "001000"
    d.mkdir(parents=True)
    (d / "gate.json").write_text(json.dumps(payload), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_failure_reason_numbers(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


GOOD = {"perf_index": 0.9936034, "min_perf_index": 1.03,
        "failure_reasons": ["perf_index=0.994<1.03"]}


def test_a_reason_that_quotes_its_own_index_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, GOOD))
    assert rep == []
    assert counts == [1, 2, 0]


def test_a_reason_that_quotes_a_rounder_index_is_reported(tmp_path):
    bad = dict(GOOD, failure_reasons=["perf_index=0.999<1.03"])
    rep, counts = _scan(_repo(tmp_path, bad))
    assert len(rep) == 1
    assert "A132-failure-reason-number" in rep[0]["check"]
    assert "0.999" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_a_reason_that_quotes_an_older_bar_is_reported(tmp_path):
    bad = dict(GOOD, failure_reasons=["perf_index=0.994<1.05"])
    rep, counts = _scan(_repo(tmp_path, bad))
    assert len(rep) == 1
    assert "min_perf_index" in rep[0]["msg"]
    assert counts == [1, 2, 1]


def test_the_printed_precision_sets_the_tolerance(tmp_path):
    coarse = {"perf_index": 0.9936034, "failure_reasons": ["perf_index=0.99<1.03"]}
    rep, counts = _scan(_repo(tmp_path, coarse))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_reason_without_the_pair_makes_no_claim(tmp_path):
    quiet = {"perf_index": 0.99, "failure_reasons": ["accuracy_failed:11/12"]}
    rep, counts = _scan(_repo(tmp_path, quiet))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_file_without_reasons_makes_no_claim(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"perf_index": 1.05, "passed": True}))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_non_numeric_index_makes_no_claim(tmp_path):
    odd = dict(GOOD, perf_index="0.9936034")
    rep, counts = _scan(_repo(tmp_path, odd))
    assert rep == []
    assert counts == [1, 0, 0]


def test_an_unreadable_gate_file_is_skipped(tmp_path):
    repo = _repo(tmp_path, GOOD)
    (repo / "benchmarks" / "results" / "gates" / "001000"
     / "gate.json").write_text("{nope", encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]
