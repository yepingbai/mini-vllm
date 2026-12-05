"""A232 -- no accepted row may rest on an accuracy certificate from a dirty tree."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _row(tmp_path, cycle, decision):
    path = tmp_path / "benchmarks" / "ledger" / ("%s.json" % cycle)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"run_id": cycle, "decision": decision}), encoding="utf-8")
    return path


def _cert(tmp_path, cycle, git_dirty="skip", payload="auto"):
    path = tmp_path / "benchmarks" / "results" / "gates" / cycle / "accuracy.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    if payload != "auto":
        path.write_text(payload, encoding="utf-8")
        return path
    data = {"passed": True, "exact": 12, "total": 12}
    if git_dirty != "skip":
        data["git_dirty"] = git_dirty
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _scan(tmp_path, ledger=True):
    if ledger:
        (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    rep = []
    counts = []
    ce.check_certificate_tree_state(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_clean_accepted_certificate_is_clean(tmp_path):
    _row(tmp_path, "033005", "accepted")
    _cert(tmp_path, "033005", git_dirty=False)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 0, 1]


def test_a_dirty_accepted_certificate_warns(tmp_path):
    _row(tmp_path, "033005", "accepted")
    _cert(tmp_path, "033005", git_dirty=True)
    rep, counts = _scan(tmp_path)
    assert len(rep) == 1
    assert counts == [1, 1, 1, 1]
    assert rep[0]["level"] == "WARN"


def test_a_dirty_rejected_certificate_is_clean(tmp_path):
    _row(tmp_path, "033005", "rejected")
    _cert(tmp_path, "033005", git_dirty=True)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 1, 0]


def test_a_dirty_certificate_without_a_row_makes_no_claim(tmp_path):
    _cert(tmp_path, "033005", git_dirty=True)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 1, 0]


def test_the_warning_names_the_cycle_and_the_tree_state(tmp_path):
    _row(tmp_path, "082254", "accepted")
    _cert(tmp_path, "082254", git_dirty=True)
    rep, _ = _scan(tmp_path)
    assert "082254" in rep[0]["msg"]
    assert "dirty" in rep[0]["msg"]
    assert "True" in rep[0]["msg"]


def test_the_warning_cites_the_certificate(tmp_path):
    _row(tmp_path, "082254", "accepted")
    path = _cert(tmp_path, "082254", git_dirty=True)
    rep, _ = _scan(tmp_path)
    assert rep[0]["path"] == str(path)


def test_a_certificate_without_a_tree_state_makes_no_claim(tmp_path):
    _row(tmp_path, "033005", "accepted")
    _cert(tmp_path, "033005", git_dirty="skip")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 0, 0, 1]


def test_a_non_boolean_tree_state_warns(tmp_path):
    _row(tmp_path, "033005", "rejected")
    _cert(tmp_path, "033005", git_dirty="yes")
    rep, counts = _scan(tmp_path)
    assert len(rep) == 1
    assert counts == [1, 0, 0, 0]
    assert "not a boolean" in rep[0]["msg"] or "cannot be" in rep[0]["msg"]


def test_a_non_boolean_tree_state_on_an_accepted_row_warns_once(tmp_path):
    _row(tmp_path, "033005", "accepted")
    _cert(tmp_path, "033005", git_dirty="yes")
    rep, counts = _scan(tmp_path)
    assert len(rep) == 1
    assert counts == [1, 0, 0, 1]


def test_a_broken_certificate_is_skipped(tmp_path):
    _row(tmp_path, "033005", "accepted")
    _cert(tmp_path, "033005", payload="{not json")
    _cert(tmp_path, "033006", git_dirty=False)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 0, 0]


def test_each_dirty_accepted_certificate_is_reported(tmp_path):
    _row(tmp_path, "033005", "accepted")
    _row(tmp_path, "091641", "accepted")
    _cert(tmp_path, "033005", git_dirty=True)
    _cert(tmp_path, "091641", git_dirty=True)
    rep, counts = _scan(tmp_path)
    assert len(rep) == 2
    assert counts == [2, 2, 2, 2]


def test_a_gate_dir_without_a_certificate_makes_no_claim(tmp_path):
    (tmp_path / "benchmarks" / "results" / "gates" / "033005").mkdir(parents=True, exist_ok=True)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_tree_without_a_gate_root_is_silent(tmp_path):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    rep = []
    counts = []
    ce.check_certificate_tree_state(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_ledger_dir_that_is_gone_claims_nothing(tmp_path):
    (tmp_path / "benchmarks").mkdir(parents=True, exist_ok=True)
    rep = []
    counts = []
    ce.check_certificate_tree_state(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    assert rep == []
    assert counts == [0, 0, 0, 0]
