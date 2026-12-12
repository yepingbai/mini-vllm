"""A242 -- the suite two artifacts of one gate directory report must be one suite.

The arm reads a gate directory that ships both ``no_gate.json`` (whose
``test_suite`` block the ledger row mirrors) and ``pytest.json`` (the artifact a
reader opens) and requires ``baseline``, ``passed``, ``failed`` and the pass count
the ``raw`` line names to agree on both sides, so a directory cannot quote one suite to the
ledger and another to whoever checks the run.
"""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _gate(tmp_path, name="202001-r3", decision=None, suite=None):
    repo = tmp_path / "repo"
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / "ledger.jsonl").write_text("", encoding="utf-8")
    gdir = repo / "benchmarks" / "results" / "gates" / name
    gdir.mkdir(parents=True, exist_ok=True)
    if decision is not None:
        (gdir / "no_gate.json").write_text(json.dumps(decision), encoding="utf-8")
    if suite is not None:
        (gdir / "pytest.json").write_text(json.dumps(suite), encoding="utf-8")
    return ledger


def _suite(counts=None, raw="3478 passed, 1 warning"):
    body = {"baseline": 3464, "passed": 3478, "failed": 0, "raw": raw, "note": "n"}
    if counts:
        body.update(counts)
    return body


def _decision(block=None, raw="3478 passed, 1 warning"):
    return {"decision": "rejected", "kind": "no_gate",
            "test_suite": block if block is not None else _suite(raw=raw)}


def _scan(paths):
    rep, counts = [], []
    ce.check_gate_suite_pair(rep, paths, counts)
    return rep, counts


def test_matching_pair_is_one_suite(tmp_path):
    ledger = _gate(tmp_path, decision=_decision(), suite=_suite())
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [1, 1, 0, 0]


def test_split_pass_count_is_reported(tmp_path):
    ledger = _gate(tmp_path, decision=_decision(_suite({"passed": 3408})), suite=_suite())
    rep, counts = _scan([str(ledger)])
    assert len(rep) == 1
    assert rep[0]["check"] == "A242-gate-suite-pair"
    assert rep[0]["level"] == "WARN"
    assert "passed" in rep[0]["msg"]
    assert counts == [1, 0, 1, 0]


def test_split_baseline_is_reported(tmp_path):
    ledger = _gate(tmp_path, decision=_decision(_suite({"baseline": 3408})), suite=_suite())
    rep, counts = _scan([str(ledger)])
    assert len(rep) == 1
    assert "baseline" in rep[0]["msg"]
    assert counts[2] == 1


def test_split_failed_count_is_reported(tmp_path):
    ledger = _gate(tmp_path, decision=_decision(_suite({"failed": 3})), suite=_suite())
    rep, counts = _scan([str(ledger)])
    assert len(rep) == 1
    assert "failed" in rep[0]["msg"]
    assert counts[2] == 1


def test_raw_line_naming_another_pass_count_is_reported(tmp_path):
    ledger = _gate(tmp_path, decision=_decision(raw="3408 passed, 1 warning"), suite=_suite())
    rep, counts = _scan([str(ledger)])
    assert len(rep) == 1
    assert "different pass counts" in rep[0]["msg"]
    assert counts == [1, 0, 0, 1]


def test_warning_suffix_on_the_raw_line_is_one_suite(tmp_path):
    ledger = _gate(tmp_path, decision=_decision(raw="3478 passed, 2 warnings"), suite=_suite())
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [1, 1, 0, 0]


def test_pending_record_makes_no_suite_claim(tmp_path):
    ledger = _gate(tmp_path, decision=_decision(_suite({"passed": 0}, raw="PENDING")), suite=_suite())
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_failed_run_makes_no_joint_claim(tmp_path):
    ledger = _gate(tmp_path, decision=_decision(_suite({"failed": 0})),
                  suite=_suite({"failed": 13, "passed": 3465}))
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_float_pass_count_is_one_suite(tmp_path):
    ledger = _gate(tmp_path, decision=_decision(_suite({"passed": 3478.0})), suite=_suite())
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [1, 1, 0, 0]


def test_pair_missing_one_side_makes_no_claim(tmp_path):
    ledger = _gate(tmp_path, decision=_decision(), suite=None)
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_decision_without_test_suite_is_counted_apart(tmp_path):
    ledger = _gate(tmp_path, decision={"decision": "rejected"}, suite=_suite())
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_non_numeric_counts_make_no_claim(tmp_path):
    ledger = _gate(tmp_path, decision=_decision(_suite({"passed": "n/a"})), suite=_suite())
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_bool_is_not_a_count(tmp_path):
    ledger = _gate(tmp_path, decision=_decision(_suite({"passed": True})), suite=_suite())
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_directory_without_both_artifacts_is_silent(tmp_path):
    ledger = _gate(tmp_path, decision=None, suite=_suite())
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_unreadable_artifact_is_skipped(tmp_path):
    ledger = _gate(tmp_path, decision=_decision(), suite=_suite())
    repo = os.path.dirname(os.path.dirname(str(ledger)))
    bad = os.path.join(repo, "benchmarks", "results", "gates", "202001-r3", "pytest.json")
    with open(bad, "w", encoding="utf-8") as f:
        f.write("{not json")
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_tree_without_ledger_root_is_silent(tmp_path):
    rep, counts = _scan([str(tmp_path / "nowhere")])
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_two_directories_are_counted_separately(tmp_path):
    ledger = _gate(tmp_path, name="202001-r3", decision=_decision(), suite=_suite())
    _gate(tmp_path, name="201001-r3", decision=_decision(_suite({"passed": 3408})), suite=_suite())
    rep, counts = _scan([str(ledger)])
    assert len(rep) == 1
    assert counts == [2, 1, 1, 0]
