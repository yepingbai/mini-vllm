"""A227 -- a gate directory that files a comparison must file its test run."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _tree(tmp_path, dirs, ledger=True):
    if ledger:
        (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    gates = tmp_path / "benchmarks" / "results" / "gates"
    for name, files in dirs.items():
        gdir = gates / name
        gdir.mkdir(parents=True, exist_ok=True)
        for fname, payload in files.items():
            (gdir / fname).write_text(payload, encoding="utf-8")
    return str(tmp_path / "benchmarks" / "ledger")


def _scan(tmp_path, dirs, ledger=True):
    root = _tree(tmp_path, dirs, ledger=ledger)
    rep = []
    counts = []
    ce.check_gate_pytest_coverage(rep, [root], counts)
    return rep, counts


def test_a_comparison_with_its_test_run_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, {"173004": {"comparison.json": "{}", "pytest.json": "{}"}})
    assert rep == []
    assert counts == [1, 1, 1, 0]


def test_a_comparison_without_a_test_run_warns(tmp_path):
    rep, counts = _scan(tmp_path, {"173004": {"comparison.json": "{}"}})
    assert counts == [1, 1, 0, 1]
    assert len(rep) == 1


def test_the_warning_names_the_directory_and_the_check(tmp_path):
    rep, _ = _scan(tmp_path, {"173004": {"comparison.json": "{}"}})
    blob = repr(rep[0])
    assert "A227-gate-pytest-coverage" in blob
    assert "173004" in blob


def test_a_decision_only_cycle_makes_no_claim(tmp_path):
    rep, counts = _scan(tmp_path, {"173004": {"no_gate.json": "{}", "pytest.json": "{}"}})
    assert rep == []
    assert counts == [1, 0, 0, 0]


def test_a_decision_only_cycle_without_pytest_makes_no_claim(tmp_path):
    rep, counts = _scan(tmp_path, {"173004": {"no_gate.json": "{}"}})
    assert rep == []
    assert counts == [1, 0, 0, 0]


def test_an_attempt_file_is_a_comparison(tmp_path):
    rep, counts = _scan(tmp_path, {"165001": {"comparison_attempt1.json": "{}"}})
    assert counts == [1, 1, 0, 1]
    assert len(rep) == 1


def test_a_precommit_comparison_is_a_comparison(tmp_path):
    rep, counts = _scan(tmp_path, {"124002": {"comparison_precommit_dirty.json": "{}"}})
    assert counts == [1, 1, 0, 1]
    assert len(rep) == 1


def test_two_comparisons_in_one_directory_count_once(tmp_path):
    rep, counts = _scan(tmp_path, {"165001": {
        "comparison_attempt1.json": "{}",
        "comparison_attempt2.json": "{}",
    }})
    assert counts == [1, 1, 0, 1]
    assert len(rep) == 1


def test_a_non_json_comparison_name_is_not_a_comparison(tmp_path):
    rep, counts = _scan(tmp_path, {"173004": {"comparison.json.bak": "{}"}})
    assert rep == []
    assert counts == [1, 0, 0, 0]


def test_counts_start_from_zero_on_every_run(tmp_path):
    root = _tree(tmp_path, {"173004": {"comparison.json": "{}"}})
    counts = [9, 9, 9, 9]
    ce.check_gate_pytest_coverage([], [root], counts)
    assert counts == [1, 1, 0, 1]


def test_a_repo_without_a_gate_tree_is_silent(tmp_path):
    rep, counts = _scan(tmp_path, {})
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_ledger_root_that_is_gone_is_silent(tmp_path):
    root = str(tmp_path / "benchmarks" / "ledger")
    rep, counts = [], [5, 5, 5, 5]
    ce.check_gate_pytest_coverage(rep, [root], counts)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_each_offending_directory_is_reported(tmp_path):
    rep, counts = _scan(tmp_path, {
        "173004": {"comparison.json": "{}"},
        "172004": {"comparison.json": "{}", "pytest.json": "{}"},
        "171001": {"comparison.json": "{}"},
    })
    assert counts == [3, 3, 1, 2]
    assert len(rep) == 2


def test_a_pytest_record_that_is_not_json_does_not_count(tmp_path):
    rep, counts = _scan(tmp_path, {"173004": {"comparison.json": "{}", "pytest.txt": "{}"}})
    assert counts == [1, 1, 0, 1]
    assert len(rep) == 1
