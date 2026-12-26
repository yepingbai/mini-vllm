"""A188: a trace's step timeline must be the run its requests report."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _step(ms, prefill=True):
    return {"schedule_ms": 0.0, "forward_ms": ms, "postprocess_ms": 0.0,
            "step_ms": ms, "is_prefill": prefill}


def _request(e2e=300.0, prefill=100.0, **kw):
    body = {"type": "request", "req_id": 1, "prompt_len": 128, "out_tokens": 4,
            "ttft_ms": prefill, "e2e_ms": e2e, "prefill_ms": prefill,
            "finish_reason": "length", "itl_ms": [66.0, 66.0, 68.0]}
    body.update(kw)
    return body


def _trace(requests=None, steps=None):
    out = [{"type": "summary", "scenario": "S1", "wall_s": 2.0}]
    out += [_request()] if requests is None else requests
    out.append({"type": "steps", "steps": [_step(100.0), _step(200.0, False)]
                if steps is None else steps})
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
    ce.check_timeline_request_closure(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_single_request_trace_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 2, 0]


def test_a_total_that_misses_the_request_is_reported(tmp_path):
    rep, _ = _scan(_repo(tmp_path, {"T.jsonl": _trace(steps=[_step(100.0)])}))
    assert len(rep) == 1
    assert "A188-timeline-request-closure" in rep[0]["check"]
    assert "e2e_ms=300.0" in rep[0]["msg"]


def test_a_prefill_total_that_misses_the_request_is_reported(tmp_path):
    steps = [_step(50.0), _step(250.0, False)]
    rep, _ = _scan(_repo(tmp_path, {"T.jsonl": _trace(steps=steps)}))
    assert len(rep) == 1
    assert "prefill_ms=100.0" in rep[0]["msg"]


def test_a_batch_is_held_to_its_last_request(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"T.jsonl": _trace(
        requests=[_request(e2e=200.0), _request(e2e=300.0)])}))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_batch_that_ends_sooner_than_its_timeline_is_reported(tmp_path):
    rep, _ = _scan(_repo(tmp_path, {"T.jsonl": _trace(
        requests=[_request(e2e=100.0), _request(e2e=200.0)])}))
    assert len(rep) == 1
    assert "the last of the 2 requests finishes at 200.00 ms" in rep[0]["msg"]


def test_a_batch_does_not_compare_the_shared_prefill(tmp_path):
    steps = [_step(50.0), _step(250.0, False)]
    rep, counts = _scan(_repo(tmp_path, {"T.jsonl": _trace(
        requests=[_request(e2e=300.0, prefill=999.0), _request(e2e=300.0, prefill=999.0)],
        steps=steps)}))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_trace_without_steps_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"T.jsonl": [
        {"type": "summary", "wall_s": 1.0}, _request()]}))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_trace_without_requests_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"T.jsonl": [
        {"type": "summary", "wall_s": 1.0}, {"type": "steps", "steps": [_step(1.0)]}]}))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_request_without_an_e2e_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"T.jsonl": _trace(requests=[_request(e2e=None)])}))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_rounding_difference_inside_one_millisecond_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"T.jsonl": _trace(steps=[_step(100.4),
                                                                _step(200.4, False)])}))
    assert rep == []
    assert counts == [1, 2, 0]


def test_two_traces_accumulate(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"A.jsonl": _trace(), "B.jsonl": _trace()}))
    assert rep == []
    assert counts == [2, 4, 0]


def test_a_repo_without_raw_traces_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, raw=False))
    assert rep == []
    assert counts == [0, 0, 0]
