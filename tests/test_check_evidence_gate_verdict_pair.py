"""A241 -- the two artifacts of one gate directory must publish one verdict."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _dir(tmp_path, cycle, gate=True, comp=True, g=None, c=None):
    gdir = tmp_path / "benchmarks" / "results" / "gates" / cycle
    gdir.mkdir(parents=True, exist_ok=True)
    gate_body = {"kind": "gate", "perf_index": 1.0612, "passed": True, "failure_reasons": []}
    gate_body.update(g or {})
    comp_body = {"kind": "gate_comparison", "perf_index": 1.0612, "passed": True, "failure_reasons": []}
    comp_body.update(c or {})
    if gate:
        (gdir / "gate.json").write_text(json.dumps(gate_body), encoding="utf-8")
    if comp:
        (gdir / "comparison.json").write_text(json.dumps(comp_body), encoding="utf-8")
    return gdir


def _scan(tmp_path, ledger=True):
    if ledger:
        (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    rep = []
    counts = []
    ce.check_gate_verdict_pair(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_one_verdict_in_both_files_is_clean(tmp_path):
    _dir(tmp_path, "202001")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 0, 0]


def test_an_index_that_moved_in_the_fourth_decimal_warns(tmp_path):
    _dir(tmp_path, "202001", c={"perf_index": 1.0613})
    rep, counts = _scan(tmp_path)
    assert len(rep) == 1
    assert counts == [1, 0, 1, 0]
    assert rep[0]["level"] == "WARN"


def test_an_index_that_differs_only_below_six_decimals_is_clean(tmp_path):
    _dir(tmp_path, "202001", c={"perf_index": 1.06120001})
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 0, 0]


def test_a_split_verdict_warns(tmp_path):
    _dir(tmp_path, "202001", c={"passed": False})
    rep, counts = _scan(tmp_path)
    assert len(rep) == 1
    assert counts == [1, 0, 0, 1]


def test_a_split_failure_list_warns(tmp_path):
    _dir(tmp_path, "202001", c={"failure_reasons": ["candidate_worktree_dirty"]})
    rep, counts = _scan(tmp_path)
    assert len(rep) == 1
    assert counts == [1, 0, 0, 1]


def test_a_pair_without_a_numeric_index_makes_no_index_claim(tmp_path):
    _dir(tmp_path, "202001", g={"perf_index": None}, c={"perf_index": None})
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 0, 0]


def test_a_directory_with_only_a_gate_record_is_silent(tmp_path):
    _dir(tmp_path, "202001", comp=False)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_directory_with_only_a_comparison_is_silent(tmp_path):
    _dir(tmp_path, "202001", gate=False)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_no_gate_directory_is_silent(tmp_path):
    gdir = tmp_path / "benchmarks" / "results" / "gates" / "202001"
    gdir.mkdir(parents=True, exist_ok=True)
    (gdir / "no_gate.json").write_text(json.dumps({"kind": "no_gate"}), encoding="utf-8")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_an_unreadable_pair_makes_no_claim(tmp_path):
    gdir = _dir(tmp_path, "202001")
    (gdir / "comparison.json").write_text("{not json", encoding="utf-8")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_the_warning_names_the_directory_and_both_indices(tmp_path):
    _dir(tmp_path, "202001", c={"perf_index": 0.9947})
    rep, _ = _scan(tmp_path)
    assert "202001" in rep[0]["msg"]
    assert "1.0612" in rep[0]["msg"]
    assert "0.9947" in rep[0]["msg"]


def test_a_missing_gate_root_is_silent(tmp_path):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    rep = []
    counts = []
    ce.check_gate_verdict_pair(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_no_ledger_root_is_silent(tmp_path):
    _dir(tmp_path, "202001", c={"passed": False})
    rep = []
    counts = []
    ce.check_gate_verdict_pair(rep, [str(tmp_path)], counts)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_only_the_directory_that_splits_warns(tmp_path):
    _dir(tmp_path, "202001")
    _dir(tmp_path, "201001-r3", c={"passed": False})
    rep, counts = _scan(tmp_path)
    assert len(rep) == 1
    assert "201001-r3" in rep[0]["msg"]
    assert counts == [2, 1, 0, 1]
