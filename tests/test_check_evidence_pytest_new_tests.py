"""A240 -- the growth a pytest.json credits must be the growth its own pair computes."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _gate(tmp_path, cycle, baseline=3436, passed=3450, new=14):
    gdir = tmp_path / "benchmarks" / "results" / "gates" / cycle
    gdir.mkdir(parents=True, exist_ok=True)
    body = {"failed": 0, "command": "python -m pytest -q"}
    if baseline is not None:
        body["baseline"] = baseline
    if passed is not None:
        body["passed"] = passed
    if new is not None:
        body["new_tests"] = new
    (gdir / "pytest.json").write_text(json.dumps(body), encoding="utf-8")
    return gdir


def _scan(tmp_path, ledger=True):
    if ledger:
        (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    rep = []
    counts = []
    ce.check_pytest_new_tests_arithmetic(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_credit_that_closes_is_clean(tmp_path):
    _gate(tmp_path, "201001")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 0, 0]


def test_a_credit_that_overshoots_warns(tmp_path):
    _gate(tmp_path, "201001", new=27)
    rep, counts = _scan(tmp_path)
    assert len(rep) == 1
    assert counts == [1, 0, 1, 0]
    assert rep[0]["level"] == "WARN"


def test_a_credit_that_undershoots_warns(tmp_path):
    _gate(tmp_path, "201001", new=5)
    rep, counts = _scan(tmp_path)
    assert len(rep) == 1
    assert counts == [1, 0, 1, 0]


def test_a_flat_suite_with_a_zero_credit_is_clean(tmp_path):
    _gate(tmp_path, "201001", baseline=3450, passed=3450, new=0)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 0, 0]


def test_a_shrinking_suite_closes_on_its_negative_growth(tmp_path):
    _gate(tmp_path, "201001", baseline=3450, passed=3440, new=-10)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 0, 0]


def test_a_credit_written_as_a_file_list_makes_no_claim(tmp_path):
    _gate(tmp_path, "201001", new=["tests/test_check_evidence_pytest_raw_copy.py"])
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_credit_written_as_a_boolean_makes_no_claim(tmp_path):
    _gate(tmp_path, "201001", new=True)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_an_artifact_without_a_baseline_makes_no_claim(tmp_path):
    _gate(tmp_path, "201001", baseline=None)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 1]


def test_an_artifact_without_a_passed_makes_no_claim(tmp_path):
    _gate(tmp_path, "201001", passed=None)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 1]


def test_an_artifact_without_a_credit_is_silent(tmp_path):
    _gate(tmp_path, "201001", new=None)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_results_dir_without_a_pytest_json_is_silent(tmp_path):
    gdir = tmp_path / "benchmarks" / "results" / "gates" / "201001"
    gdir.mkdir(parents=True, exist_ok=True)
    (gdir / "no_gate.json").write_text(json.dumps({"kind": "no_gate"}), encoding="utf-8")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_the_warning_names_the_artifact_the_credit_and_the_growth(tmp_path):
    _gate(tmp_path, "201001", new=27)
    rep, _ = _scan(tmp_path)
    assert "pytest.json" in rep[0]["msg"]
    assert "new_tests=27" in rep[0]["msg"]
    assert "= 14" in rep[0]["msg"]


def test_no_ledger_root_is_silent(tmp_path):
    _gate(tmp_path, "201001", new=27)
    rep = []
    counts = []
    ce.check_pytest_new_tests_arithmetic(rep, [str(tmp_path)], counts)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_only_the_artifact_that_disagrees_warns(tmp_path):
    _gate(tmp_path, "201001")
    _gate(tmp_path, "200001-r2", baseline=3408, passed=3436, new=27)
    rep, counts = _scan(tmp_path)
    assert len(rep) == 1
    assert "200001-r2" in rep[0]["msg"]
    assert counts == [2, 1, 1, 0]
