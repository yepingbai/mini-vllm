"""A256 -- a length-stopped request must have used the whole cap its trace declares."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _repo(tmp_path, traces):
    root = tmp_path / "repo"
    (root / "benchmarks" / "ledger").mkdir(parents=True)
    raw = root / "benchmarks" / "results" / "raw"
    raw.mkdir(parents=True)
    for name, rows in traces.items():
        with open(raw / name, "w", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row) + "\n")
    return str(root / "benchmarks" / "ledger" / "x.json")


def _scan(tmp_path, traces):
    rep = []
    counts = []
    ce.check_request_finish_closure(rep, [_repo(tmp_path, traces)], counts)
    return rep, counts


def _summary(cap=128):
    return {"type": "summary", "output_len": cap, "n_requests": 1}


def _req(tokens=128, reason="length", req_id="r0"):
    return {"type": "request", "req_id": req_id, "out_tokens": tokens, "finish_reason": reason}


def test_counts_start_at_zero(tmp_path):
    rep, counts = _scan(tmp_path, {})
    assert counts == [0, 0, 0, 0, 0, 0]
    assert rep == []


def test_length_stop_at_the_cap_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, {"a.jsonl": [_summary(), _req()]})
    assert counts == [1, 1, 0, 1, 1, 0]
    assert rep == []


def test_length_stop_short_of_the_cap_warns(tmp_path):
    rep, counts = _scan(tmp_path, {"a.jsonl": [_summary(), _req(tokens=100)]})
    assert counts == [1, 1, 0, 1, 0, 1]
    assert len(rep) == 1
    assert rep[0]["check"] == "A256-request-finish-closure"
    assert rep[0]["level"] == "WARN"


def test_unknown_reason_warns(tmp_path):
    rep, counts = _scan(tmp_path, {"a.jsonl": [_summary(), _req(reason="truncated")]})
    assert counts == [1, 0, 1, 0, 0, 0]
    assert len(rep) == 1
    assert rep[0]["check"] == "A256-request-finish-closure"


def test_stop_reason_makes_no_cap_claim(tmp_path):
    rep, counts = _scan(tmp_path, {"a.jsonl": [_summary(), _req(tokens=4, reason="stop")]})
    assert counts == [1, 1, 0, 0, 0, 0]
    assert rep == []


def test_all_four_emitted_reasons_are_known(tmp_path):
    rows = [_summary()]
    rows += [_req(tokens=8, reason=r) for r in ("stop", "eos", "max_tokens")]
    rep, counts = _scan(tmp_path, {"a.jsonl": rows})
    assert counts == [3, 3, 0, 0, 0, 0]
    assert rep == []


def test_message_names_the_request_and_the_cap(tmp_path):
    rep, _ = _scan(tmp_path, {"a.jsonl": [_summary(cap=64), _req(tokens=12, req_id="zz")]})
    assert "zz" in rep[0]["msg"]
    assert "64" in rep[0]["msg"]


def test_message_points_at_the_trace(tmp_path):
    rep, _ = _scan(tmp_path, {"a.jsonl": [_summary(), _req(tokens=7)]})
    assert rep[0]["path"].endswith(os.path.join("raw", "a.jsonl"))


def test_missing_reason_makes_no_claim(tmp_path):
    rep, counts = _scan(tmp_path, {"a.jsonl": [_summary(), {"type": "request", "out_tokens": 1}]})
    assert counts == [0, 0, 0, 0, 0, 0]
    assert rep == []


def test_empty_reason_makes_no_claim(tmp_path):
    rep, counts = _scan(tmp_path, {"a.jsonl": [_summary(), _req(tokens=1, reason="   ")]})
    assert counts == [0, 0, 0, 0, 0, 0]
    assert rep == []


def test_non_numeric_tokens_makes_no_claim(tmp_path):
    rep, counts = _scan(tmp_path, {"a.jsonl": [_summary(), _req(tokens="128")]})
    assert counts == [1, 1, 0, 1, 0, 0]
    assert rep == []


def test_absent_summary_cap_makes_no_claim(tmp_path):
    rep, counts = _scan(tmp_path, {"a.jsonl": [{"type": "summary"}, _req()]})
    assert counts == [1, 1, 0, 1, 0, 0]
    assert rep == []


def test_each_trace_judged_alone(tmp_path):
    rep, counts = _scan(tmp_path, {"a.jsonl": [_summary(), _req()],
                                   "b.jsonl": [_summary(), _req(tokens=3)]})
    assert counts == [2, 2, 0, 2, 1, 1]
    assert {r["cycle"] for r in rep} == {"b.jsonl"}


def test_missing_ledger_root_is_silent(tmp_path):
    rep = []
    counts = []
    ce.check_request_finish_closure(rep, [str(tmp_path / "nope.json")], counts)
    assert counts == [0, 0, 0, 0, 0, 0]
    assert rep == []
