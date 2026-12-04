"""A165: the numbers a comparison reports are the numbers its row files."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

SIDE = {
    "decode_tok_s": 78.76,
    "out_tok_s": 60.11,
    "primary_tok_s": 78.76,
    "primary_tok_s_cv": 0.0123,
    "primary_tok_s_values": [78.7, 78.8],
    "samples": 4,
    "ttft_cv": 0.033,
    "ttft_p50_ms": 21.5,
    "ttft_values": [21.4, 21.6],
}
METRICS = {
    "decode_b1": {"baseline": dict(SIDE), "candidate": dict(SIDE)},
    "decode_b8": {"baseline": dict(SIDE), "candidate": dict(SIDE)},
    "prefill_512": {"baseline": dict(SIDE), "candidate": dict(SIDE)},
}


class _Drop(object):
    pass


_DROP = _Drop()


def _metrics(changes=None):
    metrics = {case: {side: dict(SIDE) for side in ("baseline", "candidate")}
               for case in ("decode_b1", "decode_b8", "prefill_512")}
    for (case, side, key), value in (changes or {}).items():
        metrics[case][side][key] = value
    return metrics


def _repo(tmp_path, seen=None, named=None, row=True):
    repo = tmp_path / "repo"
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    g = repo / "benchmarks" / "results" / "gates" / "001001"
    g.mkdir(parents=True)
    data = {"kind": "gate_comparison", "run_id": "001001", "passed": False}
    if seen is not _DROP:
        data["metrics"] = _metrics() if seen is None else seen
    record = {"kind": "gate", "run_id": "001001", "decision": "rejected"}
    if named is not _DROP:
        record["metrics"] = _metrics() if named is None else named
    (g / "comparison.json").write_text(json.dumps(data), encoding="utf-8")
    if row:
        (ledger / "001001.json").write_text(json.dumps(record), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_metrics_identity(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_identical_metrics_are_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    # three cases, two sides, seven scalar fields (two lists are not scalars)
    assert counts == [1, 42, 0]


def test_a_drifted_rate_is_reported(tmp_path):
    named = _metrics({("decode_b8", "candidate", "primary_tok_s"): 80.0})
    rep, counts = _scan(_repo(tmp_path, named=named))
    assert len(rep) == 1
    assert "A165-metrics-identity" in rep[0]["check"]
    assert "decode_b8.candidate.primary_tok_s" in rep[0]["msg"]
    assert counts == [1, 42, 1]


def test_a_drifted_ttft_is_reported(tmp_path):
    seen = _metrics({("prefill_512", "baseline", "ttft_p50_ms"): 19.0})
    rep, counts = _scan(_repo(tmp_path, seen=seen))
    assert len(rep) == 1
    assert counts == [1, 42, 1]


def test_floating_point_noise_is_not_drift(tmp_path):
    named = _metrics({("decode_b1", "baseline", "decode_tok_s"): 78.76 + 1e-12})
    rep, counts = _scan(_repo(tmp_path, named=named))
    assert rep == []
    assert counts == [1, 42, 0]


def test_several_drifted_scalars_are_one_finding(tmp_path):
    named = _metrics({("decode_b1", "baseline", "decode_tok_s"): 1.0,
                        ("decode_b1", "candidate", "samples"): 9})
    rep, counts = _scan(_repo(tmp_path, named=named))
    assert len(rep) == 1
    assert counts == [1, 42, 2]


def test_a_missing_case_on_one_side_is_skipped(tmp_path):
    seen = _metrics()
    seen["decode_b8"] = {"baseline": dict(SIDE), "candidate": dict(SIDE)}
    named = _metrics()
    del named["decode_b8"]
    rep, counts = _scan(_repo(tmp_path, seen=seen, named=named))
    assert rep == []
    assert counts == [1, 28, 0]


def test_a_non_numeric_scalar_is_not_a_claim(tmp_path):
    named = _metrics({("decode_b1", "baseline", "samples"): "four"})
    rep, counts = _scan(_repo(tmp_path, named=named))
    assert rep == []
    assert counts == [1, 41, 0]


def test_a_comparison_without_metrics_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, seen=_DROP))
    assert rep == []
    assert counts == [1, 0, 0]


def test_a_row_without_metrics_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, named=_DROP))
    assert rep == []
    assert counts == [1, 0, 0]


def test_a_gate_without_a_ledger_row_is_not_counted(tmp_path):
    rep, counts = _scan(_repo(tmp_path, row=False))
    assert rep == []
    assert counts == [0, 0, 0]
