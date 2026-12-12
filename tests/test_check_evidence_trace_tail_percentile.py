"""A203 -- a summary's p99 must sit inside its own sample and above its own p50."""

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
    ce.check_trace_tail_percentile(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


SUMMARY = {"type": "summary", "ttft_p50_ms": 20.0, "ttft_p99_ms": 30.0,
           "e2e_p50_ms": 120.0, "e2e_p99_ms": 140.0,
           "itl_p50_ms": 50.0, "itl_p99_ms": 70.0}
REQUESTS = [
    {"ttft_ms": 10.0, "e2e_ms": 100.0, "itl_ms": [40.0, 50.0, 60.0]},
    {"ttft_ms": 20.0, "e2e_ms": 120.0, "itl_ms": [50.0, 50.0]},
    {"ttft_ms": 30.0, "e2e_ms": 140.0, "itl_ms": [70.0]},
]


def _trace(summary=None, requests=None):
    rows = requests if requests is not None else REQUESTS
    return [summary if summary is not None else SUMMARY] + [dict(row, type="request") for row in rows]


def test_tails_inside_their_samples_are_clean(tmp_path):
    rep, counts = _scan(tmp_path, {"S1_B1_L8_out16_T8_r0": _trace()})
    assert rep == []
    assert counts == [1, 3, 0, 3, 0]


def test_tail_above_the_largest_request_fires(tmp_path):
    summary = dict(SUMMARY, ttft_p99_ms=99.0)
    rep, counts = _scan(tmp_path, {"S1_B1_L8_out16_T8_r0": _trace(summary)})
    assert counts == [1, 3, 1, 3, 0]
    assert rep[0]["check"] == "A203-trace-tail"
    assert rep[0]["level"] == "WARN"
    assert "ttft_p99_ms" in rep[0]["msg"]
    assert "10.000..30.000" in rep[0]["msg"]


def test_tail_below_the_smallest_interval_fires_twice(tmp_path):
    summary = dict(SUMMARY, itl_p99_ms=5.0)
    rep, counts = _scan(tmp_path, {"S1_B1_L8_out16_T8_r0": _trace(summary)})
    assert counts == [1, 3, 1, 3, 1]
    assert "itl_p99_ms=5.0" in rep[0]["msg"]
    assert "40.000..70.000" in rep[0]["msg"]
    assert "itl_p50_ms=50.0" in rep[0]["msg"]


def test_swapped_medians_and_tails_break_the_ordering(tmp_path):
    summary = dict(SUMMARY, ttft_p50_ms=30.0, ttft_p99_ms=20.0)
    rep, counts = _scan(tmp_path, {"S1_B1_L8_out16_T8_r0": _trace(summary)})
    assert counts == [1, 3, 0, 3, 1]
    assert "ttft_p99_ms=20.0" in rep[0]["msg"]
    assert "ttft_p50_ms=30.0" in rep[0]["msg"]


def test_rounding_in_the_last_place_is_not_drift(tmp_path):
    summary = dict(SUMMARY, ttft_p99_ms=20.0004, e2e_p99_ms=140.0004)
    rep, counts = _scan(tmp_path, {"S1_B1_L8_out16_T8_r0": _trace(summary)})
    assert rep == []
    assert counts == [1, 3, 0, 3, 0]


def test_tail_missing_from_the_summary_is_not_a_claim(tmp_path):
    summary = {"type": "summary"}
    rep, counts = _scan(tmp_path, {"S1_B1_L8_out16_T8_r0": _trace(summary)})
    assert rep == []
    assert counts == [1, 0, 0, 0, 0]


def test_trace_without_requests_is_skipped(tmp_path):
    rep, counts = _scan(tmp_path, {"S1_B1_L8_out16_T8_r0": [SUMMARY]})
    assert rep == []
    assert counts == [0, 0, 0, 0, 0]


def test_trace_without_a_summary_is_skipped(tmp_path):
    rep, counts = _scan(tmp_path, {"S1_B1_L8_out16_T8_r0": REQUESTS})
    assert rep == []
    assert counts == [0, 0, 0, 0, 0]


def test_request_missing_a_latency_skips_that_tail(tmp_path):
    requests = [{"e2e_ms": 100.0, "itl_ms": [40.0]}, {"e2e_ms": 140.0, "itl_ms": [70.0]}]
    rep, counts = _scan(tmp_path, {"S1_B1_L8_out16_T8_r0": _trace(SUMMARY, requests)})
    assert rep == []
    assert counts == [1, 2, 0, 2, 0]


def test_boolean_tail_is_not_a_number(tmp_path):
    summary = dict(SUMMARY, ttft_p99_ms=True)
    rep, counts = _scan(tmp_path, {"S1_B1_L8_out16_T8_r0": _trace(summary)})
    assert rep == []
    assert counts == [1, 2, 0, 2, 0]


def test_unreadable_trace_is_skipped(tmp_path):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True)
    raw = tmp_path / "benchmarks" / "results" / "raw"
    raw.mkdir(parents=True)
    (raw / "S1_B1_L8_out16_T8_r0.jsonl").write_text('{"type": "summary", \n', encoding="utf-8")
    rep = []
    counts = []
    ce.check_trace_tail_percentile(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    assert rep == []
    assert counts == [0, 0, 0, 0, 0]


def test_message_names_the_trace_and_the_sample(tmp_path):
    summary = dict(SUMMARY, e2e_p99_ms=0.0)
    rep, counts = _scan(tmp_path, {"S1_B1_L8_out16_T8_r0": _trace(summary)})
    assert "benchmarks/results/raw/" in rep[0]["msg"]
    assert "request value(s)" in rep[0]["msg"] or "value(s)" in rep[0]["msg"]
    assert rep[0]["path"].endswith("S1_B1_L8_out16_T8_r0.jsonl")
