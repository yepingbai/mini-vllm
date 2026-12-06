"""A69: the samples a gate kept must come from the raw run it archived."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

DECODE = [81.0, 82.0]
TTFT = [2000.0, 2010.0]


def _reps(decode=DECODE, ttft=TTFT, out=None):
    return [{"out_tok_s": (out[i] if out else 50.0 + i),
             "decode_tok_s": decode[i] if decode else None,
             "ttft_p50_ms": ttft[i]}
            for i in range(len(ttft))]


def _side(primary=None, ttft=None):
    return {"primary_tok_s_values": list(primary if primary is not None else DECODE),
            "ttft_values": list(ttft if ttft is not None else TTFT),
            "samples": len(primary if primary is not None else DECODE)}


def _files(metrics=None, raw=None, case="decode_b8"):
    metrics = metrics or {"baseline": _side(), "candidate": _side()}
    raw = raw if raw is not None else {"baseline": {case: _reps()},
                                       "candidate": {case: _reps()}}
    return ({"kind": "gate_comparison", "metrics": {case: metrics}}, raw)


def _repo(tmp_path, comparison, raw, with_raw=True):
    ledger = tmp_path / "repo" / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    gates = tmp_path / "repo" / "benchmarks" / "results" / "gates"
    gates.mkdir(parents=True)
    d = gates / "120000"
    d.mkdir()
    (d / "comparison.json").write_text(json.dumps(comparison), encoding="utf-8")
    if with_raw:
        (d / "raw.json").write_text(json.dumps(raw), encoding="utf-8")
    return ledger


def _scan(root):
    rep, counts = [], []
    ce.check_surviving_samples(rep, [str(root)], counts)
    return rep, counts


def test_vector_drawn_from_the_raw_run_is_quiet(tmp_path):
    rep, counts = _scan(_repo(tmp_path, *_files()))
    # 2 sides x (2 primary + 2 ttft) values traced
    assert rep == []
    assert counts == [1, 8, 0]


def test_primary_value_the_run_never_measured_is_flagged(tmp_path):
    comparison, raw = _files(metrics={"baseline": _side(primary=[81.0, 99.0]),
                                      "candidate": _side()})
    rep, counts = _scan(_repo(tmp_path, comparison, raw))
    assert len(rep) == 1
    assert rep[0]["check"] == "A69-sample-not-in-raw"
    assert rep[0]["level"] == "WARN"
    assert "99.0" in rep[0]["msg"]
    assert counts == [1, 8, 1]


def test_ttft_value_the_run_never_measured_is_flagged(tmp_path):
    comparison, raw = _files(metrics={"baseline": _side(ttft=[2000.0, 1.0]),
                                      "candidate": _side()})
    rep, counts = _scan(_repo(tmp_path, comparison, raw))
    assert len(rep) == 1
    assert "ttft_values" in rep[0]["msg"]
    assert counts == [1, 8, 1]


def test_a_value_kept_twice_needs_two_raw_samples(tmp_path):
    comparison, raw = _files(metrics={"baseline": _side(primary=[81.0, 81.0]),
                                      "candidate": _side()})
    rep, counts = _scan(_repo(tmp_path, comparison, raw))
    assert len(rep) == 1
    assert counts == [1, 8, 1]


def test_prefill_falls_back_to_out_tok_s_when_the_case_has_no_decode(tmp_path):
    raw = {"baseline": {"prefill_512": _reps(decode=[], out=[900.0, 901.0])},
           "candidate": {"prefill_512": _reps(decode=[], out=[900.0, 901.0])}}
    comparison = {"kind": "gate_comparison", "metrics": {"prefill_512": {
        "baseline": {"primary_tok_s_values": [900.0, 901.0],
                     "ttft_values": list(TTFT), "samples": 2},
        "candidate": {"primary_tok_s_values": [900.0, 901.0],
                      "ttft_values": list(TTFT), "samples": 2}}}}
    rep, counts = _scan(_repo(tmp_path, comparison, raw))
    assert rep == []
    assert counts == [1, 8, 0]


def test_comparison_without_a_raw_file_is_skipped(tmp_path):
    comparison, raw = _files()
    rep, counts = _scan(_repo(tmp_path, comparison, raw, with_raw=False))
    assert rep == []
    assert counts == [0, 0, 0]


def test_missing_gates_directory_is_quiet(tmp_path):
    ledger = tmp_path / "repo" / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    rep, counts = _scan(ledger)
    assert rep == []
    assert counts == [0, 0, 0]
