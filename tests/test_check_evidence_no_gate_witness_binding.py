"""A321 -- a no-gate row and the witness it points at must be one claim.

A243 opens ``timed_path_proof`` only for a row that swears the timed path was
untouched, and even then reads one field of the witness.  These cases pin the
other half: the pointer must name a document, and the document must agree with
the row on every field the two of them state -- ``timed_path_untouched``,
``perf_index``, ``run_id`` -- and a row that concedes the timed path moved must
be witnessed by a proof that lists at least one timed file.  A prose pointer and
a field only one side states make no joint claim and stay silent.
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
    ce.check_no_gate_witness_binding(rep, paths, counts)
    return rep, counts


def test_an_agreeing_witness_is_clean(tmp_path):
    ledger = _gate(
        tmp_path,
        body=_row(timed_path_proof="timed_path_proof.json"),
        witness={"timed_path_untouched": True, "measured": False,
                 "perf_index": 1.0, "timed_path_intersection": []})
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [1, 1, 0]


def test_counters_start_at_zero(tmp_path):
    ledger = _gate(tmp_path)
    rep = []
    counts = [9, 9, 9]
    ce.check_no_gate_witness_binding(rep, [str(ledger)], counts)
    assert counts == [0, 0, 0]
    assert rep == []


def test_a_pointer_to_nothing_is_a_broken_credential(tmp_path):
    ledger = _gate(
        tmp_path,
        body=_row(timed_path_proof="timed_path_proof.json"))
    rep, counts = _scan([str(ledger)])
    assert len(rep) == 1
    assert rep[0]["check"] == "A321-no-gate-witness-missing"
    assert rep[0]["level"] == "ERROR"
    assert "timed_path_proof.json" in rep[0]["msg"]
    assert counts == [1, 0, 0]


def test_a_witness_that_is_not_an_object_is_a_broken_credential(tmp_path):
    ledger = _gate(
        tmp_path,
        body=_row(timed_path_proof="timed_path_proof.json"),
        witness=["timed_path_untouched", True])
    rep, counts = _scan([str(ledger)])
    assert [f["check"] for f in rep] == ["A321-no-gate-witness-missing"]
    assert rep[0]["level"] == "ERROR"
    assert counts == [1, 0, 0]


def test_a_prose_pointer_makes_no_file_claim(tmp_path):
    ledger = _gate(
        tmp_path,
        body=_row(timed_path_proof="本轮未改 TIMED 前缀下的任何文件，详见说明。"))
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [0, 0, 0]


def test_repo_relative_pointer_is_resolved_too(tmp_path):
    ledger = _gate(
        tmp_path,
        body=_row(timed_path_proof="benchmarks/results/gates/203001-r2/timed_path_proof.json",
                  perf_index=1.02),
        witness={"perf_index": 1.0})
    rep, counts = _scan([str(ledger)])
    assert [f["check"] for f in rep] == ["A321-no-gate-witness-disagreement"]
    assert "203001-r2/timed_path_proof.json" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_polarity_disagreement_reds_the_pair(tmp_path):
    ledger = _gate(
        tmp_path,
        body=_row(timed_path_proof="timed_path_proof.json"),
        witness={"timed_path_untouched": False})
    rep, counts = _scan([str(ledger)])
    assert [f["check"] for f in rep] == ["A321-no-gate-witness-disagreement"]
    assert rep[0]["level"] == "ERROR"
    assert "timed_path_untouched" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_index_disagreement_reds_the_pair(tmp_path):
    ledger = _gate(
        tmp_path,
        body=_row(timed_path_proof="timed_path_proof.json"),
        witness={"perf_index": 1.03})
    rep, counts = _scan([str(ledger)])
    assert [f["check"] for f in rep] == ["A321-no-gate-witness-disagreement"]
    assert "perf_index" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_an_index_only_one_side_states_makes_no_joint_claim(tmp_path):
    ledger = _gate(
        tmp_path,
        body=_row(timed_path_proof="timed_path_proof.json"),
        witness={"timed_path_untouched": True})
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [1, 1, 0]


def test_run_identity_disagreement_reds_the_pair(tmp_path):
    ledger = _gate(
        tmp_path,
        body=_row(timed_path_proof="timed_path_proof.json", run_id="203001"),
        witness={"run_id": "193001"})
    rep, counts = _scan([str(ledger)])
    assert [f["check"] for f in rep] == ["A321-no-gate-witness-disagreement"]
    assert "run_id" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_a_legacy_null_run_id_makes_no_joint_claim(tmp_path):
    ledger = _gate(
        tmp_path,
        body=_row(timed_path_proof="timed_path_proof.json", run_id="002315"),
        witness={"run_id": None})
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_conceded_move_must_be_witnessed_by_a_moved_file(tmp_path):
    ledger = _gate(
        tmp_path,
        body=_row(timed_path_proof="timed_path_proof.json",
                  timed_path_untouched=False),
        witness={"timed_path_untouched": False, "timed_path_intersection": []})
    rep, counts = _scan([str(ledger)])
    assert [f["check"] for f in rep] == ["A321-no-gate-witness-disagreement"]
    assert "timed_path_intersection" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_a_conceded_move_with_a_moved_file_is_clean(tmp_path):
    ledger = _gate(
        tmp_path,
        body=_row(timed_path_proof="timed_path_proof.json",
                  timed_path_untouched=False),
        witness={"timed_path_untouched": False,
                 "timed_path_intersection": ["mini_vllm/layers/sampler.py"]})
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [1, 1, 0]


def test_every_disagreement_of_one_row_is_reported_once(tmp_path):
    ledger = _gate(
        tmp_path,
        body=_row(timed_path_proof="timed_path_proof.json", run_id="203001",
                  timed_path_untouched=False, perf_index=1.0),
        witness={"run_id": "193001", "timed_path_untouched": True,
                 "perf_index": 1.02, "timed_path_intersection": []})
    rep, counts = _scan([str(ledger)])
    assert len(rep) == 1
    assert rep[0]["check"] == "A321-no-gate-witness-disagreement"
    for needle in ("run_id", "timed_path_untouched", "perf_index",
                   "timed_path_intersection"):
        assert needle in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_the_row_is_named_so_a_reader_can_find_it(tmp_path):
    ledger = _gate(
        tmp_path,
        body=_row(timed_path_proof="timed_path_proof.json"),
        witness={"perf_index": 1.03})
    rep, _ = _scan([str(ledger)])
    assert "benchmarks/results/gates/203001-r2/no_gate.json" in rep[0]["msg"]
    assert rep[0]["path"].endswith("no_gate.json")


def test_a_tree_without_a_ledger_root_stays_silent(tmp_path):
    rep, counts = [], []
    ce.check_no_gate_witness_binding(rep, [str(tmp_path / "nowhere" / "ledger.jsonl")], counts)
    assert rep == []
    assert counts == [0, 0, 0]
