"""A236 -- a shipped pytest log must end on the pass count its artifact records."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _gate(tmp_path, cycle, passed=100, leaf="pytest.log", text="100 passed in 3.2s"):
    gdir = tmp_path / "benchmarks" / "results" / "gates" / cycle
    gdir.mkdir(parents=True, exist_ok=True)
    if passed is not None:
        (gdir / "pytest.json").write_text(json.dumps({"passed": passed, "failed": 0}), encoding="utf-8")
    if text is not None:
        (gdir / leaf).write_text(text, encoding="utf-8")
    return gdir


def _scan(tmp_path, ledger=True):
    if ledger:
        (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    rep = []
    counts = []
    ce.check_pytest_log_pass_copy(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_log_that_agrees_is_clean(tmp_path):
    _gate(tmp_path, "193002")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 1, 0, 0]


def test_a_log_that_disagrees_warns(tmp_path):
    _gate(tmp_path, "193002", passed=99)
    rep, counts = _scan(tmp_path)
    assert len(rep) == 1
    assert counts == [1, 1, 0, 1, 0]
    assert rep[0]["level"] == "WARN"


def test_a_pytest_txt_is_read_too(tmp_path):
    _gate(tmp_path, "193002", passed=108, leaf="pytest.txt", text="108 tests, 108 passed")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 1, 0, 0]


def test_the_last_count_in_the_log_is_the_one_that_counts(tmp_path):
    _gate(tmp_path, "193002", text="3 passed in 0.1s\n5 passed in 0.2s\n100 passed in 3.2s")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 1, 0, 0]


def test_a_contradicting_log_that_agrees_earlier_still_warns(tmp_path):
    _gate(tmp_path, "193002", text="100 passed in 3.0s\n100 passed in 3.1s\n99 passed in 3.2s")
    rep, counts = _scan(tmp_path)
    assert len(rep) == 1
    assert counts == [1, 1, 0, 1, 0]


def test_a_log_without_a_pass_count_makes_no_claim(tmp_path):
    _gate(tmp_path, "193002", text="collected 100 items\nno tests ran")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 0, 0, 0, 0]


def test_a_gate_without_a_pytest_json_makes_no_claim(tmp_path):
    _gate(tmp_path, "193002", passed=None)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 0, 0, 1]


def test_a_gate_recording_a_boolean_passed_makes_no_claim(tmp_path):
    gdir = _gate(tmp_path, "193002")
    (gdir / "pytest.json").write_text(json.dumps({"passed": True}), encoding="utf-8")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 0, 0, 1]


def test_a_gate_without_a_log_is_silent(tmp_path):
    _gate(tmp_path, "193002", text=None)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0, 0]


def test_both_log_spellings_in_one_gate_are_both_read(tmp_path):
    gdir = _gate(tmp_path, "193002")
    (gdir / "pytest.txt").write_text("100 passed in 3.2s", encoding="utf-8")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [2, 2, 2, 0, 0]


def test_the_warning_names_the_gate_the_log_and_the_counts(tmp_path):
    _gate(tmp_path, "193002", passed=1194, text="1190 passed in 200.1s")
    rep, _ = _scan(tmp_path)
    assert "193002" in rep[0]["msg"]
    assert "pytest.log" in rep[0]["msg"]
    assert "1190" in rep[0]["msg"]
    assert "1194" in rep[0]["msg"]


def test_a_missing_gate_directory_is_silent(tmp_path):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    rep = []
    counts = []
    ce.check_pytest_log_pass_copy(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    assert rep == []
    assert counts == [0, 0, 0, 0, 0]


def test_no_ledger_root_is_silent(tmp_path):
    _gate(tmp_path, "193002", passed=99)
    rep = []
    counts = []
    ce.check_pytest_log_pass_copy(rep, [str(tmp_path)], counts)
    assert rep == []
    assert counts == [0, 0, 0, 0, 0]


def test_only_the_gate_that_disagrees_warns(tmp_path):
    _gate(tmp_path, "193002")
    _gate(tmp_path, "194002", passed=50, text="48 passed in 2.0s")
    rep, counts = _scan(tmp_path)
    assert len(rep) == 1
    assert "194002" in rep[0]["msg"]
    assert counts == [2, 2, 1, 1, 0]
