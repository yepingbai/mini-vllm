"""A234 -- a shipped pytest.json's collected count must close against its own parts."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _pytest_json(tmp_path, cycle, payload):
    path = tmp_path / "benchmarks" / "results" / "gates" / cycle / "pytest.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _scan(tmp_path, ledger=True):
    if ledger:
        (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    rep = []
    counts = []
    ce.check_pytest_collected_closure(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_file_whose_parts_close_is_clean(tmp_path):
    _pytest_json(tmp_path, "191001", {"collected": 100, "passed": 100, "failed": 0})
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 0, 0, 0]


def test_a_file_that_loses_a_test_warns(tmp_path):
    _pytest_json(tmp_path, "191001", {"collected": 100, "passed": 99, "failed": 0})
    rep, counts = _scan(tmp_path)
    assert len(rep) == 1
    assert counts == [1, 0, 1, 0, 0]
    assert rep[0]["level"] == "WARN"


def test_recorded_skips_count_towards_the_total(tmp_path):
    _pytest_json(tmp_path, "191001", {"collected": 100, "passed": 90, "failed": 0, "skipped": 10})
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 0, 0, 0]


def test_recorded_errors_count_towards_the_total(tmp_path):
    _pytest_json(tmp_path, "191001", {"collected": 100, "passed": 98, "failed": 0, "errors": 2})
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 0, 0, 0]


def test_an_omitted_skip_is_not_silently_forgiven(tmp_path):
    _pytest_json(tmp_path, "191001", {"collected": 100, "passed": 95, "failed": 0})
    rep, counts = _scan(tmp_path)
    assert len(rep) == 1
    assert counts == [1, 0, 1, 0, 0]


def test_a_file_without_a_collected_count_makes_no_claim(tmp_path):
    _pytest_json(tmp_path, "191001", {"passed": 100, "failed": 0})
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0, 0]


def test_a_boolean_passed_is_too_thin_to_close(tmp_path):
    _pytest_json(tmp_path, "191001", {"collected": 100, "passed": True})
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 0, 0, 0, 1]


def test_a_file_without_a_failed_count_is_too_thin_to_close(tmp_path):
    _pytest_json(tmp_path, "191001", {"collected": 100, "passed": 100})
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 0, 0, 0, 1]


def test_an_early_stopping_command_is_excused(tmp_path):
    _pytest_json(tmp_path, "191001", {"collected": 100, "passed": 3, "failed": 0,
                                      "command": "python -m pytest -q -x"})
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 0, 0, 1, 0]


def test_a_maxfail_command_is_excused(tmp_path):
    _pytest_json(tmp_path, "191001", {"collected": 100, "passed": 3, "failed": 1,
                                      "command": "python -m pytest -q --maxfail=1"})
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 0, 0, 1, 0]


def test_the_warning_names_the_gate_and_the_numbers(tmp_path):
    _pytest_json(tmp_path, "182254", {"collected": 1200, "passed": 1194, "failed": 0})
    rep, _ = _scan(tmp_path)
    assert "182254" in rep[0]["msg"]
    assert "1200" in rep[0]["msg"]
    assert "1194" in rep[0]["msg"]


def test_no_gate_directory_is_silent(tmp_path):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    rep = []
    counts = []
    ce.check_pytest_collected_closure(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    assert rep == []
    assert counts == [0, 0, 0, 0, 0]


def test_no_ledger_root_is_silent(tmp_path):
    rep = []
    counts = []
    ce.check_pytest_collected_closure(rep, [str(tmp_path)], counts)
    assert rep == []
    assert counts == [0, 0, 0, 0, 0]


def test_only_the_file_that_does_not_close_warns(tmp_path):
    _pytest_json(tmp_path, "191001", {"collected": 100, "passed": 100, "failed": 0})
    _pytest_json(tmp_path, "192001", {"collected": 100, "passed": 97, "failed": 0})
    rep, counts = _scan(tmp_path)
    assert len(rep) == 1
    assert "192001" in rep[0]["msg"]
    assert counts == [2, 1, 1, 0, 0]
