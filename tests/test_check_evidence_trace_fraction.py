"""A194 -- a trace's utilisation figures must be fractions of the machine."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _write(raw, name, summary):
    with open(os.path.join(raw, name + ".jsonl"), "w", encoding="utf-8") as f:
        f.write(json.dumps(summary) + "\n")
        f.write(json.dumps({"type": "request", "req_id": 0, "itl_ms": [1.0]}) + "\n")


def _scan(tmp_path, traces):
    root = tmp_path / "benchmarks" / "ledger"
    root.mkdir(parents=True, exist_ok=True)
    raw = tmp_path / "benchmarks" / "results" / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    for name, summary in traces:
        _write(str(raw), name, summary)
    rep = []
    counts = []
    ce.check_trace_fraction_range(rep, [str(root)], counts)
    return rep, counts


def test_fractions_inside_the_unit_interval_are_clean(tmp_path):
    rep, counts = _scan(tmp_path, [("S1_B1_L8_out16_T8_r0",
                                    {"type": "summary", "cpu_util": 0.42, "kv_usage_peak": 0.5})])
    assert rep == []
    assert counts == [1, 2, 0]


def test_percentage_cpu_fires(tmp_path):
    rep, counts = _scan(tmp_path, [("S1_B1_L8_out16_T8_r0",
                                    {"type": "summary", "cpu_util": 480.0, "kv_usage_peak": 0.5})])
    assert counts == [1, 2, 1]
    assert rep[0]["check"] == "A194-trace-fraction"
    assert rep[0]["level"] == "WARN"
    assert "cpu_util=480.0" in rep[0]["msg"]


def test_kv_above_its_budget_fires(tmp_path):
    rep, counts = _scan(tmp_path, [("S1_B1_L8_out16_T8_r0",
                                    {"type": "summary", "cpu_util": 0.4, "kv_usage_peak": 3.2})])
    assert counts == [1, 2, 1]
    assert "kv_usage_peak=3.2" in rep[0]["msg"]


def test_negative_fraction_fires(tmp_path):
    rep, counts = _scan(tmp_path, [("S1_B1_L8_out16_T8_r0",
                                    {"type": "summary", "cpu_util": -0.1})])
    assert counts == [1, 1, 1]


def test_boundary_values_are_inside(tmp_path):
    rep, counts = _scan(tmp_path, [("S1_B1_L8_out16_T8_r0",
                                    {"type": "summary", "cpu_util": 0.0, "kv_usage_peak": 1.0})])
    assert rep == []
    assert counts == [1, 2, 0]


def test_null_kv_mark_is_skipped(tmp_path):
    rep, counts = _scan(tmp_path, [("S9_C1", {"type": "summary", "cpu_util": 0.5,
                                              "kv_usage_peak": None})])
    assert rep == []
    assert counts == [1, 1, 0]


def test_missing_fields_are_skipped(tmp_path):
    rep, counts = _scan(tmp_path, [("S1_B1_L8_out16_T8_r0", {"type": "summary"})])
    assert rep == []
    assert counts == [1, 0, 0]


def test_each_trace_is_counted_once(tmp_path):
    rep, counts = _scan(tmp_path, [
        ("S1_B1_L8_out16_T8_r0", {"type": "summary", "cpu_util": 0.4, "kv_usage_peak": 0.2}),
        ("S1_B1_L8_out16_T8_r1", {"type": "summary", "cpu_util": 0.6, "kv_usage_peak": 0.3})])
    assert rep == []
    assert counts == [2, 4, 0]


def test_boolean_is_not_a_fraction(tmp_path):
    rep, counts = _scan(tmp_path, [("S1_B1_L8_out16_T8_r0",
                                    {"type": "summary", "cpu_util": True})])
    assert rep == []
    assert counts == [1, 0, 0]


def test_missing_raw_directory_is_quiet(tmp_path):
    root = tmp_path / "benchmarks" / "ledger"
    root.mkdir(parents=True)
    rep = []
    counts = []
    ce.check_trace_fraction_range(rep, [str(tmp_path / "nowhere")], counts)
    assert rep == []
    assert counts == [0, 0, 0]


def test_unreadable_trace_is_skipped(tmp_path):
    root = tmp_path / "benchmarks" / "ledger"
    root.mkdir(parents=True)
    raw = tmp_path / "benchmarks" / "results" / "raw"
    raw.mkdir(parents=True)
    (raw / "S1_B1_L8_out16_T8_r0.jsonl").write_text('{"type": "summary", "cpu_util": \n',
                                                    encoding="utf-8")
    rep = []
    counts = []
    ce.check_trace_fraction_range(rep, [str(root)], counts)
    assert rep == []
    assert counts == [0, 0, 0]


def test_message_points_at_the_offending_field(tmp_path):
    rep, counts = _scan(tmp_path, [("S1_B1_L8_out16_T8_r0",
                                    {"type": "summary", "kv_usage_peak": 3.2})])
    assert rep[0]["path"].endswith("S1_B1_L8_out16_T8_r0.jsonl")
    assert "fraction" in rep[0]["msg"]
