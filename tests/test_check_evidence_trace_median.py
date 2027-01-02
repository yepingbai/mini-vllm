"""A202 -- a median a summary prints must be the median of its own requests."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _scan(tmp_path, traces):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    raw = tmp_path / "benchmarks" / "results" / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    for name, lines in traces.items():
        (raw / (name + ".jsonl")).write_text(
            "\n".join(json.dumps(line) for line in lines) + "\n", encoding="utf-8")
    rep = []
    counts = []
    ce.check_trace_median(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


SUMMARY = {"type": "summary", "ttft_p50_ms": 20.0, "e2e_p50_ms": 120.0, "itl_p50_ms": 50.0}
REQUESTS = [
    {"type": "request", "ttft_ms": 10.0, "e2e_ms": 100.0, "itl_ms": [40.0, 50.0, 60.0]},
    {"type": "request", "ttft_ms": 20.0, "e2e_ms": 120.0, "itl_ms": [50.0, 50.0]},
    {"type": "request", "ttft_ms": 30.0, "e2e_ms": 140.0, "itl_ms": [70.0]},
]


def _trace(summary=None, requests=None):
    rows = requests if requests is not None else REQUESTS
    return [summary if summary is not None else SUMMARY] + [dict(row, type="request") for row in rows]


def test_true_medians_are_clean(tmp_path):
    rep, counts = _scan(tmp_path, {"S1_B1_L8_out16_T8_r0": _trace()})
    assert rep == []
    assert counts == [1, 3, 0]


def test_mean_instead_of_median_fires(tmp_path):
    summary = dict(SUMMARY, ttft_p50_ms=20.0, e2e_p50_ms=2.0)
    requests = [{"ttft_ms": 1.0, "e2e_ms": 2.0}, {"ttft_ms": 50.0, "e2e_ms": 2.0},
                {"ttft_ms": 51.0, "e2e_ms": 2.0}]
    rep, counts = _scan(tmp_path, {"S1_B1_L8_out16_T8_r0": _trace(summary, requests)})
    assert counts == [1, 2, 1]
    assert rep[0]["check"] == "A202-trace-median"
    assert rep[0]["level"] == "WARN"
    assert "ttft_p50_ms" in rep[0]["msg"]
    assert "20.0" in rep[0]["msg"] and "50.000" in rep[0]["msg"]


def test_interval_median_uses_every_request(tmp_path):
    summary = dict(SUMMARY, ttft_p50_ms=1.0, e2e_p50_ms=2.0, itl_p50_ms=30.0)
    requests = [{"ttft_ms": 1.0, "e2e_ms": 2.0, "itl_ms": [10.0, 10.0]},
                {"ttft_ms": 1.0, "e2e_ms": 2.0, "itl_ms": [90.0, 90.0]}]
    rep, counts = _scan(tmp_path, {"S1_B1_L8_out16_T8_r0": _trace(summary, requests)})
    assert counts == [1, 3, 1]
    assert "itl_p50_ms" in rep[0]["msg"]


def test_rounding_in_the_last_place_is_not_drift(tmp_path):
    summary = dict(SUMMARY, ttft_p50_ms=20.0004)
    rep, counts = _scan(tmp_path, {"S1_B1_L8_out16_T8_r0": _trace(summary)})
    assert rep == []
    assert counts == [1, 3, 0]


def test_median_missing_from_the_summary_is_not_a_claim(tmp_path):
    summary = {"type": "summary"}
    rep, counts = _scan(tmp_path, {"S1_B1_L8_out16_T8_r0": _trace(summary)})
    assert rep == []
    assert counts == [1, 0, 0]


def test_trace_without_requests_is_skipped(tmp_path):
    rep, counts = _scan(tmp_path, {"S1_B1_L8_out16_T8_r0": [SUMMARY]})
    assert rep == []
    assert counts == [0, 0, 0]


def test_trace_without_a_summary_is_skipped(tmp_path):
    rep, counts = _scan(tmp_path, {"S1_B1_L8_out16_T8_r0": REQUESTS})
    assert rep == []
    assert counts == [0, 0, 0]


def test_request_missing_a_latency_skips_that_median(tmp_path):
    requests = [{"ttft_ms": 10.0, "e2e_ms": 100.0}, {"ttft_ms": 20.0}]
    rep, counts = _scan(tmp_path, {"S1_B1_L8_out16_T8_r0": _trace(SUMMARY, requests)})
    assert counts == [1, 1, 1]
    assert "ttft_p50_ms" in rep[0]["msg"]


def test_boolean_latency_is_not_a_number(tmp_path):
    requests = [{"ttft_ms": True, "e2e_ms": 100.0}, {"ttft_ms": 20.0, "e2e_ms": 120.0}]
    rep, counts = _scan(tmp_path, {"S1_B1_L8_out16_T8_r0": _trace(SUMMARY, requests)})
    assert counts == [1, 1, 1]
    assert "e2e_p50_ms" in rep[0]["msg"]


def test_missing_raw_directory_is_quiet(tmp_path):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True)
    rep = []
    counts = []
    ce.check_trace_median(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    assert rep == []
    assert counts == [0, 0, 0]


def test_unreadable_trace_is_skipped(tmp_path):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True)
    raw = tmp_path / "benchmarks" / "results" / "raw"
    raw.mkdir(parents=True)
    (raw / "S1_B1_L8_out16_T8_r0.jsonl").write_text('{"type": "summary", \n', encoding="utf-8")
    rep = []
    counts = []
    ce.check_trace_median(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    assert rep == []
    assert counts == [0, 0, 0]


def test_message_names_the_trace_and_the_sample(tmp_path):
    summary = dict(SUMMARY, e2e_p50_ms=0.0)
    rep, counts = _scan(tmp_path, {"S1_B1_L8_out16_T8_r0": _trace(summary)})
    assert "benchmarks/results/raw/" in rep[0]["msg"]
    assert "request value(s)" in rep[0]["msg"]
    assert rep[0]["path"].endswith("S1_B1_L8_out16_T8_r0.jsonl")
