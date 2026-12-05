"""A185: a trace file's summary record must be the trace it summarizes."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _summary(**kw):
    base = {"type": "summary", "scenario": "S1", "threads": 8, "batch": 2,
            "n_requests": 2, "prompt_len": 128, "output_len": 32, "wall_s": 2.0,
            "ttft_p50_ms": 100.0, "e2e_p50_ms": 1000.0,
            "out_tok_s": 32.0, "total_tok_s": 160.0, "req_s": 1.0}
    base.update(kw)
    return base


def _requests():
    return [{"type": "request", "req_id": 1, "prompt_len": 128, "out_tokens": 32,
             "ttft_ms": 100.0, "e2e_ms": 1000.0},
            {"type": "request", "req_id": 2, "prompt_len": 128, "out_tokens": 32,
             "ttft_ms": 120.0, "e2e_ms": 1200.0}]


def _trace(summary=None, requests=None):
    out = [summary if summary is not None else _summary()]
    out += _requests() if requests is None else requests
    out.append({"type": "steps", "steps": [{"step_ms": 2000.0}]})
    return out


def _repo(tmp_path, traces=None):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    raw = repo / "benchmarks" / "results" / "raw"
    raw.mkdir(parents=True)
    for name, records in (traces or {"T.jsonl": _trace()}).items():
        (raw / name).write_text(
            "\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_raw_trace_summary(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_faithful_summary_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 8, 0]


def test_a_wrong_request_count_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"T.jsonl": _trace(_summary(n_requests=3))}))
    assert len(rep) == 1
    assert "A185-raw-trace-summary" in rep[0]["check"]
    assert "n_requests=3" in rep[0]["msg"]
    assert counts == [1, 8, 1]


def test_a_wrong_prompt_length_is_reported(tmp_path):
    rep, _ = _scan(_repo(tmp_path, {"T.jsonl": _trace(_summary(prompt_len=256))}))
    assert len(rep) == 1
    assert "prompt_len=256" in rep[0]["msg"]


def test_a_wrong_output_length_is_reported(tmp_path):
    rep, _ = _scan(_repo(tmp_path, {"T.jsonl": _trace(_summary(output_len=16))}))
    assert len(rep) == 1
    assert "output_len=16" in rep[0]["msg"]


def test_a_p50_outside_its_own_requests_is_reported(tmp_path):
    rep, _ = _scan(_repo(tmp_path, {"T.jsonl": _trace(_summary(ttft_p50_ms=999.0))}))
    assert len(rep) == 1
    assert "ttft_p50_ms=999.0" in rep[0]["msg"]


def test_a_p50_that_rounds_from_a_request_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"T.jsonl": _trace(_summary(ttft_p50_ms=100.0))}))
    assert rep == []
    assert counts == [1, 8, 0]


def test_a_wrong_out_tok_s_is_reported(tmp_path):
    rep, _ = _scan(_repo(tmp_path, {"T.jsonl": _trace(_summary(out_tok_s=99.0))}))
    assert len(rep) == 1
    assert "out_tok_s=99.0" in rep[0]["msg"]


def test_a_rate_within_one_printed_digit_is_clean(tmp_path):
    # 64 out tokens / 2.0 s = 32.0/s; 32.01 is exactly one unit of the last printed digit.
    rep, counts = _scan(_repo(tmp_path, {"T.jsonl": _trace(_summary(out_tok_s=32.01))}))
    assert rep == []
    assert counts == [1, 8, 0]


def test_a_wrong_req_s_is_reported(tmp_path):
    rep, _ = _scan(_repo(tmp_path, {"T.jsonl": _trace(_summary(req_s=5.0))}))
    assert len(rep) == 1
    assert "req_s=5.0" in rep[0]["msg"]


def test_a_trace_without_requests_is_skipped_for_identity(tmp_path):
    records = [_summary(n_requests=0, req_s=0.0, out_tok_s=0.0, total_tok_s=0.0)]
    rep, counts = _scan(_repo(tmp_path, {"T.jsonl": records}))
    assert rep == []
    assert counts == [1, 3, 0]


def test_a_trace_without_a_summary_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"T.jsonl": _requests()}))
    assert rep == []
    assert counts == [0, 0, 0]


def test_each_trace_is_read(tmp_path):
    good = _trace()
    bad = _trace(_summary(n_requests=9))
    rep, counts = _scan(_repo(tmp_path, {"A.jsonl": good, "B.jsonl": bad}))
    assert len(rep) == 1
    assert rep[0]["path"].endswith("B.jsonl")
    assert counts == [2, 16, 1]
