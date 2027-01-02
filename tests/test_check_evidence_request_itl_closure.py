"""A187: a request's token intervals must account for its own decode time."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _request(itl=None, out_tokens=4, ttft=100.0, e2e=400.0, **kw):
    body = {"type": "request", "req_id": 1, "prompt_len": 128, "out_tokens": out_tokens,
            "ttft_ms": ttft, "e2e_ms": e2e, "finish_reason": "length",
            "itl_ms": [100.0, 100.0, 100.0] if itl is None else itl}
    body.update(kw)
    return body


def _trace(requests=None):
    out = [{"type": "summary", "scenario": "S1", "wall_s": 2.0}]
    out += [_request()] if requests is None else requests
    return out


def _repo(tmp_path, traces=None, raw=True):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    if raw:
        d = repo / "benchmarks" / "results" / "raw"
        d.mkdir(parents=True)
        for name, records in (traces or {"T.jsonl": _trace()}).items():
            (d / name).write_text(
                "\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_request_itl_closure(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_closed_request_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 2, 0]


def test_a_list_too_short_for_the_token_count_is_reported(tmp_path):
    rep, _ = _scan(_repo(tmp_path, {"T.jsonl": _trace([_request(itl=[100.0, 100.0])])}))
    assert len(rep) == 1
    assert "A187-request-itl-closure" in rep[0]["check"]
    assert "2 interval(s) for 4 output token(s)" in rep[0]["msg"]
    assert "1 too few" in rep[0]["msg"]


def test_a_list_too_long_for_the_token_count_is_reported(tmp_path):
    four = [100.0, 100.0, 100.0, 0.0]
    rep, _ = _scan(_repo(tmp_path, {"T.jsonl": _trace([_request(itl=four)])}))
    assert len(rep) == 1
    assert "1 too many" in rep[0]["msg"]


def test_intervals_that_do_not_sum_to_the_window_are_reported(tmp_path):
    rep, _ = _scan(_repo(tmp_path, {"T.jsonl": _trace([_request(itl=[10.0, 10.0, 10.0])])}))
    assert len(rep) == 1
    assert "e2e_ms=400.0" in rep[0]["msg"]
    assert "ttft_ms=100.0" in rep[0]["msg"]


def test_an_empty_interval_list_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"T.jsonl": _trace([_request(itl=[])])}))
    assert rep == []
    assert counts == [1, 0, 0]


def test_a_request_with_a_single_token_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"T.jsonl": _trace(
        [_request(itl=[], out_tokens=1)])}))
    assert rep == []
    assert counts == [1, 0, 0]


def test_a_non_list_itl_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"T.jsonl": _trace([_request(itl=100.0)])}))
    assert rep == []
    assert counts == [1, 0, 0]


def test_a_missing_latency_still_checks_the_count(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"T.jsonl": _trace(
        [_request(itl=[100.0, 100.0, 100.0], ttft=None)])}))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_sub_millisecond_rounding_difference_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"T.jsonl": _trace(
        [_request(itl=[100.0, 100.0, 100.4])])}))
    assert rep == []
    assert counts == [1, 2, 0]


def test_two_requests_accumulate(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"T.jsonl": _trace([_request(), _request()])}))
    assert rep == []
    assert counts == [2, 4, 0]


def test_a_trace_without_requests_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"T.jsonl": [{"type": "summary", "wall_s": 1.0}]}))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_repo_without_raw_traces_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, raw=False))
    assert rep == []
    assert counts == [0, 0, 0]
