"""A139: a 12/12 verdict must have measured every case the golden defines."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

GOLDEN = {"schema_version": 1,
          "accuracy_cases": [{"id": "acc-01", "prompt": "a", "expected_token_ids": [1]},
                             {"id": "acc-02", "prompt": "b", "expected_token_ids": [2]},
                             {"id": "acc-03", "prompt": "c", "expected_token_ids": [3]}]}


def _repo(tmp_path, ids=("acc-01", "acc-02", "acc-03"), golden=None, write_cases=True,
          sub="repo"):
    repo = tmp_path / sub
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    (repo / "benchmarks" / "golden").mkdir(parents=True)
    (repo / "benchmarks" / "golden" / "golden.json").write_text(
        json.dumps(GOLDEN if golden is None else golden), encoding="utf-8")
    gates = repo / "benchmarks" / "results" / "gates"
    d = gates / "001000"
    d.mkdir(parents=True)
    report = {"mode": "exact", "exact": len(ids), "total": len(ids), "passed": True}
    if write_cases:
        report["cases"] = [{"id": cid, "exact": True} for cid in ids]
    (d / "accuracy.json").write_text(json.dumps(report), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_accuracy_case_coverage(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_report_covering_every_case_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_dropped_case_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, ids=("acc-01", "acc-02")))
    assert len(rep) == 1
    assert "A139-accuracy-case-coverage" in rep[0]["check"]
    assert "acc-03" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_a_case_the_golden_does_not_define_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, ids=("acc-01", "acc-02", "acc-03", "acc-99")))
    assert len(rep) == 1
    assert "acc-99" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_a_duplicated_case_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, ids=("acc-01", "acc-01", "acc-02", "acc-03")))
    assert len(rep) == 1
    assert "reported twice" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_two_missing_cases_are_named(tmp_path):
    rep, counts = _scan(_repo(tmp_path, ids=("acc-01",)))
    assert len(rep) == 1
    assert "acc-02" in rep[0]["msg"] and "acc-03" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_a_report_without_a_case_list_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, write_cases=False))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_golden_that_will_not_parse_is_skipped(tmp_path):
    repo = _repo(tmp_path)
    (repo / "benchmarks" / "golden" / "golden.json").write_text("{not json",
                                                               encoding="utf-8")
    rep, counts = _scan(repo)
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_golden_with_no_cases_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, golden={"schema_version": 1,
                                                "accuracy_cases": []}))
    assert rep == []
    assert counts == [0, 0, 0]
