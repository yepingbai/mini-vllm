"""A226 -- a row's metrics must cover exactly the cases the golden defines."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce

CASES = ("decode_b1", "decode_b8", "prefill_512")


def _golden(tmp_path, cases=CASES, payload="auto"):
    path = tmp_path / "benchmarks" / "golden" / "golden.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    if payload != "auto":
        path.write_text(payload, encoding="utf-8")
    else:
        path.write_text(json.dumps({"perf_cases": {c: {"prompt_token_ids": [1]} for c in cases}}),
                        encoding="utf-8")
    return path


def _row(tmp_path, run_id, cases=CASES):
    metrics = {c: {"baseline": {}, "candidate": {}, "ratio_tok_s": 1.0} for c in cases}
    path = tmp_path / "benchmarks" / "ledger" / ("%s.json" % run_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"run_id": run_id, "metrics": metrics}), encoding="utf-8")
    return path


def _scan(tmp_path, ledger=True):
    if ledger:
        (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    rep = []
    counts = []
    ce.check_metric_case_set(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_row_that_measures_the_golden_cases_is_clean(tmp_path):
    _golden(tmp_path)
    _row(tmp_path, "000001")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 3, 1, 0]


def test_every_row_is_read(tmp_path):
    _golden(tmp_path)
    _row(tmp_path, "000001")
    _row(tmp_path, "000002")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [2, 3, 2, 0]


def test_a_row_that_measures_an_extra_case_fires(tmp_path):
    _golden(tmp_path)
    _row(tmp_path, "000001", CASES + ("decode_b16",))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 3, 0, 1]
    assert rep[0]["check"] == "A226-metric-case-set"
    assert rep[0]["level"] == "WARN"
    assert "extra: ['decode_b16']" in rep[0]["msg"]


def test_a_row_that_skips_a_golden_case_fires(tmp_path):
    _golden(tmp_path)
    _row(tmp_path, "000001", ("decode_b1", "decode_b8"))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 3, 0, 1]
    assert "missing: ['prefill_512']" in rep[0]["msg"]


def test_an_empty_metrics_block_claims_no_measurement(tmp_path):
    _golden(tmp_path)
    path = tmp_path / "benchmarks" / "ledger" / "000001.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"run_id": "000001", "metrics": {}}), encoding="utf-8")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 3, 0, 0]


def test_a_row_without_metrics_is_skipped(tmp_path):
    _golden(tmp_path)
    path = tmp_path / "benchmarks" / "ledger" / "000001.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"run_id": "000001"}), encoding="utf-8")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 3, 0, 0]


def test_a_metrics_block_that_is_not_an_object_is_skipped(tmp_path):
    _golden(tmp_path)
    path = tmp_path / "benchmarks" / "ledger" / "000001.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"run_id": "000001", "metrics": ["decode_b1"]}), encoding="utf-8")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 3, 0, 0]


def test_a_golden_without_perf_cases_means_no_claim(tmp_path):
    _golden(tmp_path, payload=json.dumps({"accuracy_cases": []}))
    _row(tmp_path, "000001")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_an_unreadable_golden_means_no_claim(tmp_path):
    _golden(tmp_path, payload="{not json")
    _row(tmp_path, "000001")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_missing_golden_means_no_claim(tmp_path):
    _row(tmp_path, "000001")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_ledger_dir_that_is_gone_claims_no_drift(tmp_path):
    _golden(tmp_path)
    rep, counts = _scan(tmp_path, ledger=False)
    assert rep == []
    assert counts[0] == 0
    assert counts[3] == 0


def test_a_ledger_with_no_rows_still_counts_the_golden(tmp_path):
    _golden(tmp_path)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 3, 0, 0]


def test_the_warning_names_the_row_and_the_golden(tmp_path):
    _golden(tmp_path)
    fp = _row(tmp_path, "000007", ("decode_b1",))
    rep, _ = _scan(tmp_path)
    assert rep[0]["cycle"] == "000007"
    assert rep[0]["path"] == str(fp)
    assert rep[0]["line"]
    assert "benchmarks/golden/golden.json defines" in rep[0]["msg"]
    assert "advisory" in rep[0]["msg"]
