"""A151: a comparison round must state the three ratios its index divides."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

CASES = ["decode_b1", "decode_b8", "prefill_512"]


def _round(n, **override):
    row = {"round": n, "order": "ABBA", "start_order": "baseline-first",
           "decode_b1": 1.01, "decode_b8": 1.02, "prefill_512": 1.03,
           "perf_index": 1.02}
    for k, v in override.items():
        if v is _DROP:
            row.pop(k, None)
        else:
            row[k] = v
    return row


class _Drop(object):
    pass


_DROP = _Drop()


def _repo(tmp_path, rounds=None, sub="repo"):
    repo = tmp_path / sub
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    g = repo / "benchmarks" / "results" / "gates" / "001001"
    g.mkdir(parents=True)
    data = {"kind": "gate", "run_id": "001001"}
    if rounds is not _DROP:
        data["rounds"] = rounds
    (g / "comparison.json").write_text(json.dumps(data), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_comparison_round_cases(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_four_complete_rounds_are_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [_round(i) for i in range(1, 5)]))
    assert rep == []
    assert counts == [1, 4, 0]


def test_a_round_missing_a_case_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [_round(1), _round(2, prefill_512=_DROP)]))
    assert len(rep) == 1
    assert "A151-comparison-round-cases" in rep[0]["check"]
    assert "prefill_512" in rep[0]["msg"]
    assert counts == [1, 2, 1]


def test_a_null_ratio_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [_round(1, decode_b8=None)]))
    assert len(rep) == 1
    assert "decode_b8" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_a_non_numeric_ratio_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [_round(1, decode_b1="1.01")]))
    assert len(rep) == 1
    assert "decode_b1" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_a_boolean_is_not_a_ratio(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [_round(1, decode_b1=True)]))
    assert len(rep) == 1
    assert counts == [1, 1, 1]


def test_both_lost_cases_are_named(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [
        _round(1, decode_b1=_DROP, prefill_512=_DROP)]))
    assert len(rep) == 1
    assert "decode_b1" in rep[0]["msg"] and "prefill_512" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_a_file_without_rounds_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _DROP))
    assert rep == []
    assert counts == [0, 0, 0]


def test_rounds_that_are_not_a_list_are_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"round": 1}))
    assert rep == []
    assert counts == [0, 0, 0]


def test_only_the_incomplete_round_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, [
        _round(1), _round(2), _round(3, decode_b8=_DROP), _round(4)]))
    assert len(rep) == 1
    assert "round 3" in rep[0]["msg"]
    assert counts == [1, 4, 1]
