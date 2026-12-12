"""A213 -- a snapshot bundle's ledger copy must be the row it was cut from."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce

ROW = {"run_id": "r1", "decision": "accepted", "perf_index": 1.0969167441521719,
       "metrics": {"decode_b8": {"candidate": {"decode_tok_s": 78.7643590802359}}}}


def _bundle(tmp_path, copy=None, master=None, name="v001", copypath=True):
    vdir = tmp_path / "benchmarks" / "results" / "versions" / name
    vdir.mkdir(parents=True, exist_ok=True)
    if copypath:
        (vdir / "ledger.jsonl").write_text(json.dumps(copy if copy is not None else ROW),
                                           encoding="utf-8")
    if master is not False:
        d = tmp_path / "benchmarks" / "ledger"
        d.mkdir(parents=True, exist_ok=True)
        m = master if master is not None else ROW
        (d / ("%s.json" % m["run_id"])).write_text(json.dumps(m), encoding="utf-8")


def _scan(tmp_path):
    rep = []
    counts = []
    ce.check_version_ledger_copy(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_copy_that_is_its_row_is_clean(tmp_path):
    _bundle(tmp_path)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 4, 4, 0]


def test_a_rewritten_verdict_fires(tmp_path):
    _bundle(tmp_path)
    m = dict(ROW, decision="rejected")
    _bundle(tmp_path, master=m)
    rep, counts = _scan(tmp_path)
    assert counts == [1, 4, 3, 1]
    assert rep[0]["check"] == "A213-ledger-copy"
    assert rep[0]["level"] == "WARN"
    assert 'decision is "accepted" in the copy but "rejected" in the master row' in rep[0]["msg"]


def test_a_corrected_perf_index_fires(tmp_path):
    _bundle(tmp_path)
    _bundle(tmp_path, master=dict(ROW, perf_index=1.0))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 4, 3, 1]
    assert "perf_index is 1.0969167441521719 in the copy but 1.0 in the master row" in rep[0]["msg"]


def test_a_nested_metric_drift_fires(tmp_path):
    _bundle(tmp_path)
    m = json.loads(json.dumps(ROW))
    m["metrics"]["decode_b8"]["candidate"]["decode_tok_s"] = 80.0
    _bundle(tmp_path, master=m)
    rep, counts = _scan(tmp_path)
    assert counts == [1, 4, 3, 1]
    assert "metrics is " in rep[0]["msg"]


def test_a_field_the_copy_dropped_fires(tmp_path):
    _bundle(tmp_path)
    m = dict(ROW, branch="bench-dev-improved-r1-agent1")
    _bundle(tmp_path, master=m)
    rep, counts = _scan(tmp_path)
    assert counts == [1, 5, 4, 1]
    assert 'branch is null in the copy but "bench-dev-improved-r1-agent1" in the master row' in rep[0]["msg"]


def test_a_field_the_master_dropped_fires(tmp_path):
    _bundle(tmp_path)
    m = {k: v for k, v in ROW.items() if k != "decision"}
    _bundle(tmp_path, master=m)
    rep, counts = _scan(tmp_path)
    assert counts == [1, 4, 3, 1]
    assert 'decision is "accepted" in the copy but null in the master row' in rep[0]["msg"]


def test_a_copy_with_no_master_row_fires(tmp_path):
    _bundle(tmp_path, master=False)
    rep, counts = _scan(tmp_path)
    assert counts == [1, 1, 0, 1]
    assert "the copy names run r1 but benchmarks/ledger/r1.json is not readable" in rep[0]["msg"]


def test_a_nested_order_change_is_not_drift(tmp_path):
    _bundle(tmp_path)
    m = {"perf_index": ROW["perf_index"], "decision": ROW["decision"], "run_id": "r1",
         "metrics": {"decode_b8": {"candidate": {"decode_tok_s": 78.7643590802359}}}}
    _bundle(tmp_path, master=m)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 4, 4, 0]


def test_a_copy_without_a_run_id_is_skipped(tmp_path):
    _bundle(tmp_path, copy={"decision": "accepted"})
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_bundle_without_a_copy_is_skipped(tmp_path):
    _bundle(tmp_path, copypath=False)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_five_of_many_drifting_fields_are_named(tmp_path):
    _bundle(tmp_path)
    m = dict(ROW, decision="rejected", perf_index=1.0, branch="b", agent="a", kind="no_gate",
             proposal_id="p")
    _bundle(tmp_path, master=m)
    rep, counts = _scan(tmp_path)
    assert counts == [1, 8, 2, 6]
    assert len(rep) == 1
    assert rep[0]["msg"].count("in the copy but") == 5


def test_two_bundles_accumulate(tmp_path):
    _bundle(tmp_path, name="v001")
    _bundle(tmp_path, name="v002")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [2, 8, 8, 0]
