"""A239 -- a shipped pytest.json must end on the pass count it records."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _gate(tmp_path, cycle, passed=447, raw="447 passed, 1 warning in 512.9s"):
    gdir = tmp_path / "benchmarks" / "results" / "gates" / cycle
    gdir.mkdir(parents=True, exist_ok=True)
    body = {"failed": 0, "errors": 0, "skipped": 0, "command": "python -m pytest -q"}
    if passed is not None:
        body["passed"] = passed
    if raw is not None:
        body["raw"] = raw
    (gdir / "pytest.json").write_text(json.dumps(body), encoding="utf-8")
    return gdir


def _scan(tmp_path, ledger=True):
    if ledger:
        (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    rep = []
    counts = []
    ce.check_pytest_raw_copy(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_an_artifact_that_agrees_is_clean(tmp_path):
    _gate(tmp_path, "200001")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 1, 0, 0]


def test_an_artifact_that_disagrees_warns(tmp_path):
    _gate(tmp_path, "200001", passed=1190)
    rep, counts = _scan(tmp_path)
    assert len(rep) == 1
    assert counts == [1, 1, 0, 1, 0]
    assert rep[0]["level"] == "WARN"


def test_the_last_count_in_the_line_is_the_one_that_counts(tmp_path):
    _gate(tmp_path, "200001", raw="447 passed in 500.0s\n447 passed in 512.9s")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 1, 0, 0]


def test_a_line_with_warnings_still_resolves(tmp_path):
    _gate(tmp_path, "200001", raw="447 passed, 3 warnings in 512.9s")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 1, 0, 0]


def test_an_artifact_without_a_raw_line_makes_no_claim(tmp_path):
    _gate(tmp_path, "200001", raw=None)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 0, 0, 0, 1]


def test_an_artifact_without_a_numeric_passed_makes_no_claim(tmp_path):
    _gate(tmp_path, "200001", passed=None)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 0, 0, 0, 1]


def test_an_artifact_recording_a_boolean_passed_makes_no_claim(tmp_path):
    _gate(tmp_path, "200001", passed=True)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 0, 0, 0, 1]


def test_a_raw_line_naming_no_count_makes_no_claim(tmp_path):
    _gate(tmp_path, "200001", raw="no tests ran in 0.01s")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 0, 0, 0, 1]


def test_a_results_subdirectory_beyond_gates_is_read_too(tmp_path):
    d = tmp_path / "benchmarks" / "results" / "versions" / "v011"
    d.mkdir(parents=True, exist_ok=True)
    (d / "pytest.json").write_text(json.dumps({"passed": 447, "raw": "447 passed"}), encoding="utf-8")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 1, 0, 0]


def test_a_results_dir_without_a_pytest_json_is_silent(tmp_path):
    gdir = tmp_path / "benchmarks" / "results" / "gates" / "200001"
    gdir.mkdir(parents=True, exist_ok=True)
    (gdir / "no_gate.json").write_text(json.dumps({"kind": "no_gate"}), encoding="utf-8")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0, 0]


def test_the_warning_names_the_artifact_the_quoted_count_and_the_recorded_one(tmp_path):
    _gate(tmp_path, "200001", passed=1190, raw="447 passed in 512.9s")
    rep, _ = _scan(tmp_path)
    assert "pytest.json" in rep[0]["msg"]
    assert "447" in rep[0]["msg"]
    assert "1190" in rep[0]["msg"]


def test_a_missing_results_directory_is_silent(tmp_path):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    rep = []
    counts = []
    ce.check_pytest_raw_copy(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    assert rep == []
    assert counts == [0, 0, 0, 0, 0]


def test_no_ledger_root_is_silent(tmp_path):
    _gate(tmp_path, "200001", passed=1190)
    rep = []
    counts = []
    ce.check_pytest_raw_copy(rep, [str(tmp_path)], counts)
    assert rep == []
    assert counts == [0, 0, 0, 0, 0]


def test_only_the_artifact_that_disagrees_warns(tmp_path):
    _gate(tmp_path, "200001")
    _gate(tmp_path, "195001-r2", passed=3408, raw="3436 passed, 1 warning in 194.3s")
    rep, counts = _scan(tmp_path)
    assert len(rep) == 1
    assert "195001-r2" in rep[0]["msg"]
    assert counts == [2, 2, 1, 1, 0]
