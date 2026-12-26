"""A247 -- a gate record must name the bench-dev branch the cycle worked on.

Every cycle works on ``bench-dev-improved-<run>-agent1`` and the record it writes says so.
No arm reads that field: the registry keys rows by cycle and the ledger by run_id, so a
record could name ``prerelease`` or ``main`` and every check would stay green. The arm
requires the prefix a cycle may work under.
"""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _gate(tmp_path, name="212002-r3", branch=None):
    repo = tmp_path / "repo"
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / "ledger.jsonl").write_text("", encoding="utf-8")
    gdir = repo / "benchmarks" / "results" / "gates" / name
    gdir.mkdir(parents=True, exist_ok=True)
    body = {"decision": "rejected", "perf_index": 1.0}
    if branch is not None:
        body["branch"] = branch
    (gdir / "no_gate.json").write_text(json.dumps(body), encoding="utf-8")
    return ledger


def _scan(paths):
    rep, counts = [], []
    ce.check_gate_record_branch(rep, paths, counts)
    return rep, counts


def test_bench_dev_branch_closes(tmp_path):
    ledger = _gate(tmp_path, branch="bench-dev-improved-212002-r3-agent1")
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [1, 1, 0]


def test_release_branch_is_reported(tmp_path):
    ledger = _gate(tmp_path, branch="prerelease")
    rep, counts = _scan([str(ledger)])
    assert len(rep) == 1
    assert rep[0]["check"] == "A247-gate-record-branch"
    assert rep[0]["level"] == "WARN"
    assert "'prerelease'" in rep[0]["msg"]
    assert counts == [1, 0, 1]


def test_main_is_reported(tmp_path):
    ledger = _gate(tmp_path, branch="main")
    rep, counts = _scan([str(ledger)])
    assert len(rep) == 1
    assert counts == [1, 0, 1]


def test_other_feature_branch_is_reported(tmp_path):
    ledger = _gate(tmp_path, branch="feature/x")
    rep, counts = _scan([str(ledger)])
    assert len(rep) == 1
    assert counts == [1, 0, 1]


def test_empty_branch_makes_no_claim(tmp_path):
    ledger = _gate(tmp_path, branch="   ")
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [0, 0, 0]


def test_missing_branch_makes_no_claim(tmp_path):
    ledger = _gate(tmp_path)
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [0, 0, 0]


def test_non_string_branch_makes_no_claim(tmp_path):
    ledger = _gate(tmp_path, branch=7)
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [0, 0, 0]


def test_prefix_is_the_whole_claim(tmp_path):
    ledger = _gate(tmp_path, branch="bench-dev-improved-")
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [1, 1, 0]


def test_branch_with_agents_suffix_closes(tmp_path):
    ledger = _gate(tmp_path, branch="bench-dev-improved-211004-agent1")
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [1, 1, 0]


def test_directory_without_record_is_silent(tmp_path):
    repo = tmp_path / "repo"
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / "ledger.jsonl").write_text("", encoding="utf-8")
    (repo / "benchmarks" / "results" / "gates" / "empty").mkdir(parents=True, exist_ok=True)
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [0, 0, 0]


def test_unreadable_record_is_skipped(tmp_path):
    ledger = _gate(tmp_path, branch="prerelease")
    bad = os.path.join(os.path.dirname(os.path.dirname(str(ledger))),
                       "benchmarks", "results", "gates", "212002-r3", "no_gate.json")
    with open(bad, "w", encoding="utf-8") as f:
        f.write("{not json")
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [0, 0, 0]


def test_tree_without_ledger_root_is_silent(tmp_path):
    rep, counts = _scan([str(tmp_path / "nowhere")])
    assert rep == []
    assert counts == [0, 0, 0]


def test_gate_root_missing_is_silent(tmp_path):
    repo = tmp_path / "repo"
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / "ledger.jsonl").write_text("", encoding="utf-8")
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [0, 0, 0]


def test_two_records_are_counted_separately(tmp_path):
    ledger = _gate(tmp_path, name="212002-r3", branch="bench-dev-improved-212002-r3-agent1")
    _gate(tmp_path, name="211004", branch="prerelease")
    rep, counts = _scan([str(ledger)])
    assert len(rep) == 1
    assert counts == [2, 1, 1]
