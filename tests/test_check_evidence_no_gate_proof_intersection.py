"""A243 -- a no-gate row must not contradict the witness its own pointer names.

``no_gate.json`` swears ``timed_path_untouched`` and points at a proof with
``timed_path_proof``.  The arm already sets the claim against ``perf_index``; these
cases pin that the pointer is opened too, so a row cannot swear the timed path was
untouched while the witness it cites records a non-empty ``timed_path_intersection``.
A prose pointer, a missing witness and a witness without the field make no joint
claim and stay silent.
"""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _gate(tmp_path, name="203001-r2", body=None, witness=None,
          witness_name="timed_path_proof.json"):
    repo = tmp_path / "repo"
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / "ledger.jsonl").write_text("", encoding="utf-8")
    gdir = repo / "benchmarks" / "results" / "gates" / name
    gdir.mkdir(parents=True, exist_ok=True)
    if witness is not None:
        (gdir / witness_name).write_text(json.dumps(witness), encoding="utf-8")
    if body is not None:
        (gdir / "no_gate.json").write_text(json.dumps(body), encoding="utf-8")
    return ledger


def _row(**kw):
    body = {"kind": "no_gate", "decision": "rejected", "perf_index": 1.0,
            "timed_path_untouched": True, "passed": False}
    body.update(kw)
    return body


def _scan(paths):
    rep, counts = [], []
    ce.check_no_gate_parity(rep, paths, counts)
    return rep, counts


def test_witness_with_a_nonempty_intersection_reds_the_claim(tmp_path):
    ledger = _gate(
        tmp_path,
        body=_row(timed_path_proof="timed_path_proof.json"),
        witness={"measured": True,
                 "timed_path_intersection": ["mini_vllm/engine/llm_engine.py"]})
    rep, counts = _scan([str(ledger)])
    assert len(rep) == 1
    assert rep[0]["check"] == "A243-timed-path-proof-intersection"
    assert rep[0]["level"] == "ERROR"
    assert "timed_path_proof.json" in rep[0]["msg"]
    assert "mini_vllm/engine/llm_engine.py" in rep[0]["msg"]
    assert counts == [1, 1, 0]


def test_repo_relative_pointer_is_resolved_too(tmp_path):
    ledger = _gate(
        tmp_path,
        body=_row(timed_path_proof="benchmarks/results/gates/203001-r2/timed_path_proof.json"),
        witness={"measured": True,
                 "timed_path_intersection": ["mini_vllm/engine/llm_engine.py"]})
    rep, counts = _scan([str(ledger)])
    assert len(rep) == 1
    assert rep[0]["level"] == "ERROR"
    assert "benchmarks/results/gates/203001-r2/timed_path_proof.json" in rep[0]["msg"]


def test_witness_with_an_empty_intersection_stays_clean(tmp_path):
    ledger = _gate(
        tmp_path,
        body=_row(timed_path_proof="timed_path_proof.json"),
        witness={"measured": False, "timed_path_intersection": []})
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [1, 1, 0]


def test_prose_list_pointer_makes_no_joint_claim(tmp_path):
    ledger = _gate(
        tmp_path,
        body=_row(timed_path_proof=["no engine file moved this cycle",
                                    "git diff base..HEAD is empty on mini_vllm/"]))
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [1, 1, 0]


def test_missing_witness_makes_no_joint_claim(tmp_path):
    ledger = _gate(
        tmp_path,
        body=_row(timed_path_proof="not_a_file.json"))
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [1, 1, 0]
