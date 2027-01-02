"""A201 -- a case's two measurement views must record the same fields."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _scan(tmp_path, gates):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    for run, doc in gates.items():
        path = tmp_path / "benchmarks" / "results" / "gates" / run / "comparison.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc), encoding="utf-8")
    rep = []
    counts = []
    ce.check_gate_measure_symmetry(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def _doc(metrics):
    return {"run_id": "1", "metrics": metrics}


def test_symmetric_case_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, {"1": _doc({"decode_b1": {
        "baseline": {"out_tok_s": 1.0, "cv": 0.01},
        "candidate": {"out_tok_s": 1.1, "cv": 0.02}}})})
    assert rep == []
    assert counts == [1, 2, 0]


def test_field_only_on_the_baseline_fires(tmp_path):
    rep, counts = _scan(tmp_path, {"1": _doc({"decode_b8": {
        "baseline": {"out_tok_s": 1.0, "ttft_values": [1, 2]},
        "candidate": {"out_tok_s": 1.1}}})})
    assert counts == [1, 2, 1]
    assert rep[0]["check"] == "A201-gate-measure-symmetry"
    assert rep[0]["level"] == "WARN"
    assert "ttft_values" in rep[0]["msg"]
    assert "decode_b8" in rep[0]["msg"]


def test_field_only_on_the_candidate_fires(tmp_path):
    rep, counts = _scan(tmp_path, {"1": _doc({"prefill_512": {
        "baseline": {"primary_tok_s": 1.0},
        "candidate": {"primary_tok_s": 1.1, "samples": 4}}})})
    assert counts == [1, 2, 1]
    assert "candidate records samples" in rep[0]["msg"]
    assert "baseline view lacks" in rep[0]["msg"]


def test_both_directions_are_named(tmp_path):
    rep, counts = _scan(tmp_path, {"1": _doc({"decode_b1": {
        "baseline": {"a": 1}, "candidate": {"b": 2}}})})
    assert counts == [1, 2, 1]
    assert "baseline records a" in rep[0]["msg"]
    assert "candidate records b" in rep[0]["msg"]


def test_case_without_both_views_is_skipped(tmp_path):
    rep, counts = _scan(tmp_path, {"1": _doc({"decode_b1": {"baseline": {"a": 1}}})})
    assert rep == []
    assert counts == [0, 0, 0]


def test_case_whose_views_are_not_objects_is_skipped(tmp_path):
    rep, counts = _scan(tmp_path, {"1": _doc({"decode_b1": {
        "baseline": [1, 2], "candidate": {"a": 1}}})})
    assert rep == []
    assert counts == [0, 0, 0]


def test_gate_without_metrics_is_quiet(tmp_path):
    rep, counts = _scan(tmp_path, {"1": {"run_id": "1"}})
    assert rep == []
    assert counts == [0, 0, 0]


def test_missing_gates_directory_is_quiet(tmp_path):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True)
    rep = []
    counts = []
    ce.check_gate_measure_symmetry(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    assert rep == []
    assert counts == [0, 0, 0]


def test_unreadable_gate_is_skipped(tmp_path):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True)
    path = tmp_path / "benchmarks" / "results" / "gates" / "1" / "comparison.json"
    path.parent.mkdir(parents=True)
    path.write_text('{"metrics": ', encoding="utf-8")
    rep = []
    counts = []
    ce.check_gate_measure_symmetry(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    assert rep == []
    assert counts == [0, 0, 0]


def test_every_case_of_a_gate_is_read(tmp_path):
    rep, counts = _scan(tmp_path, {"1": _doc({
        "decode_b1": {"baseline": {"a": 1}, "candidate": {"a": 2}},
        "decode_b8": {"baseline": {"a": 1}, "candidate": {"a": 2}},
        "prefill_512": {"baseline": {"a": 1}, "candidate": {"a": 2}}})})
    assert rep == []
    assert counts == [3, 3, 0]


def test_message_names_the_gate_and_points_at_the_artifact(tmp_path):
    rep, counts = _scan(tmp_path, {"7": _doc({"decode_b1": {
        "baseline": {"a": 1}, "candidate": {}}})})
    assert "7 decode_b1" in rep[0]["msg"]
    assert rep[0]["path"].endswith("7/comparison.json")


def test_metrics_that_is_not_an_object_is_skipped(tmp_path):
    rep, counts = _scan(tmp_path, {"1": {"run_id": "1", "metrics": ["decode_b1"]}})
    assert rep == []
    assert counts == [0, 0, 0]
