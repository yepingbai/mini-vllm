"""A199 -- a trace's KV high-water mark must be the maximum of its own steps."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _scan(tmp_path, traces):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    raw = tmp_path / "benchmarks" / "results" / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    for name, summary, steps in traces:
        lines = [json.dumps(summary)] if summary is not None else []
        if steps is not None:
            lines.append(json.dumps({"type": "steps", "steps": steps}))
        (raw / (name + ".jsonl")).write_text("\n".join(lines) + "\n", encoding="utf-8")
    rep = []
    counts = []
    ce.check_trace_kv_peak(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


SUMMARY = {"type": "summary", "kv_usage_peak": 0.31, "wall_s": 12.0}
STEPS = [{"kv_usage": 0.12}, {"kv_usage": 0.31}]


def test_peak_matching_the_steps_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, [("S1_B1_L8_out16_T8_r0", SUMMARY, STEPS)])
    assert rep == []
    assert counts == [1, 1, 0]


def test_peak_below_the_steps_fires(tmp_path):
    summary = dict(SUMMARY, kv_usage_peak=0.12)
    rep, counts = _scan(tmp_path, [("S1_B1_L8_out16_T8_r0", summary, STEPS)])
    assert counts == [1, 1, 1]
    assert rep[0]["check"] == "A199-trace-kv-peak"
    assert rep[0]["level"] == "WARN"
    assert "0.12" in rep[0]["msg"] and "0.31" in rep[0]["msg"]
    assert rep[0]["path"].endswith("S1_B1_L8_out16_T8_r0.jsonl")


def test_rounding_in_the_last_place_is_not_drift(tmp_path):
    summary = dict(SUMMARY, kv_usage_peak=0.312)
    rep, counts = _scan(tmp_path, [("S1_B1_L8_out16_T8_r0", summary, [{"kv_usage": 0.3125}])])
    assert rep == []
    assert counts == [1, 1, 0]


def test_half_unit_beyond_the_rounding_fires(tmp_path):
    summary = dict(SUMMARY, kv_usage_peak=0.310)
    rep, counts = _scan(tmp_path, [("S1_B1_L8_out16_T8_r0", summary, [{"kv_usage": 0.313}])])
    assert counts == [1, 1, 1]


def test_transport_run_without_a_peak_is_skipped(tmp_path):
    summary = {"type": "summary", "kv_usage_peak": None}
    rep, counts = _scan(tmp_path, [("S9_C1", summary, [{"kv_usage": 0.5}])])
    assert rep == []
    assert counts == [0, 0, 0]


def test_trace_without_steps_is_skipped(tmp_path):
    rep, counts = _scan(tmp_path, [("S1_B1_L8_out16_T8_r0", SUMMARY, None)])
    assert rep == []
    assert counts == [0, 0, 0]


def test_steps_without_numeric_marks_are_skipped(tmp_path):
    rep, counts = _scan(tmp_path, [("S1_B1_L8_out16_T8_r0", SUMMARY,
                                    [{"kv_usage": None}, {"other": 1}])])
    assert rep == []
    assert counts == [0, 0, 0]


def test_boolean_mark_is_not_a_number(tmp_path):
    rep, counts = _scan(tmp_path, [("S1_B1_L8_out16_T8_r0", SUMMARY, [{"kv_usage": True}])])
    assert rep == []
    assert counts == [0, 0, 0]


def test_each_trace_is_counted_once(tmp_path):
    rep, counts = _scan(tmp_path, [
        ("S1_B1_L8_out16_T8_r0", SUMMARY, STEPS),
        ("S1_B1_L8_out16_T8_r1", dict(SUMMARY, kv_usage_peak=0.5), [{"kv_usage": 0.5}])])
    assert rep == []
    assert counts == [2, 2, 0]


def test_missing_raw_directory_is_quiet(tmp_path):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True)
    rep = []
    counts = []
    ce.check_trace_kv_peak(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    assert rep == []
    assert counts == [0, 0, 0]


def test_unreadable_trace_is_skipped(tmp_path):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True)
    raw = tmp_path / "benchmarks" / "results" / "raw"
    raw.mkdir(parents=True)
    (raw / "S1_B1_L8_out16_T8_r0.jsonl").write_text('{"type": "steps", \n', encoding="utf-8")
    rep = []
    counts = []
    ce.check_trace_kv_peak(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    assert rep == []
    assert counts == [0, 0, 0]


def test_message_names_both_views(tmp_path):
    summary = dict(SUMMARY, kv_usage_peak=0.0)
    rep, counts = _scan(tmp_path, [("S1_B1_L8_out16_T8_r0", summary, STEPS)])
    assert "steps line" in rep[0]["msg"]
    assert "high-water mark" in rep[0]["msg"]
