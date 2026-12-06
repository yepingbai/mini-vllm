"""A225 -- a comparison's perf_index must be the cube root of its case ratios."""

import json
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _metrics(b8=1.1, b1=1.1, prefill=1.1, keys=None):
    keys = keys or {}
    return {
        "decode_b8": {keys.get("decode_b8", "ratio_tok_s"): b8},
        "decode_b1": {keys.get("decode_b1", "ratio_tok_s"): b1},
        "prefill_512": {keys.get("prefill_512", "ratio_ttft_base_over_candidate"): prefill},
    }


def _gate(tmp_path, name, perf_index, metrics=None, extra=None):
    payload = {"cycle": name, "perf_index": perf_index,
               "metrics": _metrics() if metrics is None else metrics}
    if extra:
        payload.update(extra)
    path = tmp_path / "benchmarks" / "results" / "gates" / name / "comparison.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _scan(tmp_path, ledger=True):
    if ledger:
        (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    rep = []
    counts = []
    ce.check_comparison_perf_index_closure(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_headline_that_closes_is_clean(tmp_path):
    _gate(tmp_path, "000001", math.prod([1.1, 1.1, 1.1]) ** (1.0 / 3.0))
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 3, 1, 0]


def test_every_artifact_is_read(tmp_path):
    _gate(tmp_path, "000001", 1.0, _metrics(1.0, 1.0, 1.0))
    _gate(tmp_path, "000002", 1.0, _metrics(1.0, 1.0, 1.0))
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [2, 6, 2, 0]


def test_a_hand_edited_headline_fires(tmp_path):
    _gate(tmp_path, "000001", 1.05, _metrics(1.0, 1.0, 1.0))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 3, 0, 1]
    assert rep[0]["check"] == "A225-perf-index-closure"
    assert rep[0]["level"] == "WARN"
    assert "perf_index=1.05" in rep[0]["msg"]
    assert "close to 1.0" in rep[0]["msg"]


def test_an_arithmetic_mean_instead_of_the_geometric_mean_fires(tmp_path):
    ratios = (1.2, 1.0, 1.0)
    _gate(tmp_path, "000001", sum(ratios) / 3.0, _metrics(*ratios))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 3, 0, 1]


def test_a_prefill_ratio_spelled_the_other_way_is_read(tmp_path):
    keys = {"prefill_512": "ratio_ttft_base_over_candidate"}
    _gate(tmp_path, "000001", 1.0, _metrics(1.0, 1.0, 1.0, keys))
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 3, 1, 0]


def test_two_ratios_are_left_to_the_ratio_arm(tmp_path):
    _gate(tmp_path, "000001", 1.0, {"decode_b8": {"ratio_tok_s": 1.0},
                                    "decode_b1": {"ratio_tok_s": 1.0}})
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_case_without_a_ratio_is_left_alone(tmp_path):
    _gate(tmp_path, "000001", 1.0, {"decode_b8": {"ratio_tok_s": 1.0},
                                    "decode_b1": {"ratio_tok_s": 1.0},
                                    "prefill_512": {"ttft_p50_ms": 900.0}})
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_an_artifact_without_a_headline_claims_nothing(tmp_path):
    _gate(tmp_path, "000001", None)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_gate_without_a_comparison_is_skipped(tmp_path):
    path = tmp_path / "benchmarks" / "results" / "gates" / "000001" / "no_gate.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"cycle": "000001", "perf_index": 1.0}), encoding="utf-8")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_an_unreadable_artifact_is_left_to_the_reader_arms(tmp_path):
    path = tmp_path / "benchmarks" / "results" / "gates" / "000001" / "comparison.json"
    path.parent.mkdir(parents=True)
    path.write_text("{not json", encoding="utf-8")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_no_gates_dir_means_no_claim(tmp_path):
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_no_ledger_root_means_no_claim(tmp_path):
    rep, counts = _scan(tmp_path, ledger=False)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_the_warning_names_the_gate_dir_and_the_headline(tmp_path):
    page = _gate(tmp_path, "000007", 0.9, _metrics(1.0, 1.0, 1.0))
    rep, _ = _scan(tmp_path)
    assert rep[0]["cycle"] == "000007"
    assert rep[0]["path"] == str(page)
    assert rep[0]["line"]
    assert "advisory" in rep[0]["msg"]
