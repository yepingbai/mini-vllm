"""A231 -- a shipped pytest.json's delta must be its own passed minus baseline."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _pytest(tmp_path, cycle, passed=None, baseline=None, delta=None, payload="auto"):
    path = tmp_path / "benchmarks" / "results" / "gates" / cycle / "pytest.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    if payload != "auto":
        path.write_text(payload, encoding="utf-8")
        return path
    data = {"command": "python -m pytest -q", "failed": 0, "errors": 0, "skipped": 0}
    for key, value in (("passed", passed), ("baseline", baseline), ("delta", delta)):
        if value is not None:
            data[key] = value
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _scan(tmp_path, ledger=True):
    if ledger:
        (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    rep = []
    counts = []
    ce.check_pytest_delta_arithmetic(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_delta_that_subtracts_is_clean(tmp_path):
    _pytest(tmp_path, "033005", passed=100, baseline=90, delta=10)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_delta_that_does_not_subtract_warns(tmp_path):
    _pytest(tmp_path, "091641", passed=994, baseline=986, delta=0)
    rep, counts = _scan(tmp_path)
    assert len(rep) == 1
    assert counts == [1, 1, 1]
    assert rep[0]["level"] == "WARN"


def test_the_warning_names_the_cycle_and_both_numbers(tmp_path):
    _pytest(tmp_path, "120420", passed=921, baseline=905, delta=19)
    rep, _ = _scan(tmp_path)
    message = rep[0]["msg"]
    assert "120420" in message
    assert "19" in message
    assert "16" in message


def test_the_warning_cites_the_shipped_file(tmp_path):
    path = _pytest(tmp_path, "091641", passed=994, baseline=986, delta=0)
    rep, _ = _scan(tmp_path)
    assert rep[0]["path"] == str(path)


def test_a_negative_delta_that_subtracts_is_clean(tmp_path):
    _pytest(tmp_path, "033005", passed=90, baseline=94, delta=-4)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_file_without_a_delta_makes_no_claim(tmp_path):
    _pytest(tmp_path, "033005", passed=994, baseline=986)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 0, 0]


def test_a_file_without_a_baseline_makes_no_claim(tmp_path):
    _pytest(tmp_path, "033005", passed=994, delta=8)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 0, 0]


def test_a_file_without_a_passed_count_makes_no_claim(tmp_path):
    _pytest(tmp_path, "033005", baseline=986, delta=8)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 0, 0]


def test_a_boolean_delta_makes_no_claim(tmp_path):
    _pytest(tmp_path, "033005", passed=994, baseline=986, delta=True)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 0, 0]


def test_a_broken_file_is_skipped(tmp_path):
    _pytest(tmp_path, "033005", payload="{not json")
    _pytest(tmp_path, "033006", passed=100, baseline=90, delta=10)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 0]


def test_each_contradiction_is_reported_on_its_own_cycle(tmp_path):
    _pytest(tmp_path, "091641", passed=994, baseline=986, delta=0)
    _pytest(tmp_path, "120420", passed=921, baseline=905, delta=19)
    rep, counts = _scan(tmp_path)
    assert len(rep) == 2
    assert counts == [2, 2, 2]


def test_a_gate_dir_without_pytest_json_makes_no_claim(tmp_path):
    (tmp_path / "benchmarks" / "results" / "gates" / "033005").mkdir(parents=True, exist_ok=True)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_tree_without_a_gate_root_is_silent(tmp_path):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    rep = []
    counts = []
    ce.check_pytest_delta_arithmetic(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_ledger_dir_that_is_gone_claims_nothing(tmp_path):
    (tmp_path / "benchmarks").mkdir(parents=True, exist_ok=True)
    rep = []
    counts = []
    ce.check_pytest_delta_arithmetic(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    assert rep == []
    assert counts == [0, 0, 0]
