"""A237 -- a no-gate artifact's test_suite must end on the count it records."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _gate(tmp_path, cycle, passed=447, raw="447 passed in 512.9s", suite=True):
    gdir = tmp_path / "benchmarks" / "results" / "gates" / cycle
    gdir.mkdir(parents=True, exist_ok=True)
    body = {"decision": "rejected", "kind": "no_gate"}
    if suite:
        block = {}
        if raw is not None:
            block["raw"] = raw
        if passed is not None:
            block["passed"] = passed
        body["test_suite"] = block
    (gdir / "no_gate.json").write_text(json.dumps(body), encoding="utf-8")
    return gdir


def _scan(tmp_path, ledger=True):
    if ledger:
        (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    rep = []
    counts = []
    ce.check_no_gate_suite_copy(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_suite_that_agrees_is_clean(tmp_path):
    _gate(tmp_path, "194003")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 1, 0, 0]


def test_a_suite_that_disagrees_warns(tmp_path):
    _gate(tmp_path, "194003", passed=1194, raw="447 passed in 512.9s")
    rep, counts = _scan(tmp_path)
    assert len(rep) == 1
    assert counts == [1, 1, 0, 1, 0]
    assert rep[0]["level"] == "WARN"


def test_the_last_count_in_the_quoted_line_is_the_one_that_counts(tmp_path):
    _gate(tmp_path, "194003", raw="1 failed, 447 passed in 512.9s\n447 passed in 520.1s")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 1, 0, 0]


def test_a_quoted_line_with_warnings_still_resolves(tmp_path):
    _gate(tmp_path, "194003", raw="447 passed, 3 warnings in 512.9s")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 1, 0, 0]


def test_a_suite_without_a_raw_line_makes_no_claim(tmp_path):
    _gate(tmp_path, "194003", raw=None)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 0, 0, 0, 1]


def test_a_suite_without_a_numeric_passed_makes_no_claim(tmp_path):
    _gate(tmp_path, "194003", passed=None)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 0, 0, 0, 1]


def test_a_suite_recording_a_boolean_passed_makes_no_claim(tmp_path):
    _gate(tmp_path, "194003", passed=True)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 0, 0, 0, 1]


def test_a_raw_line_naming_no_count_makes_no_claim(tmp_path):
    _gate(tmp_path, "194003", raw="collected 447 items, no tests ran")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 0, 0, 0, 1]


def test_a_gate_without_a_no_gate_artifact_is_silent(tmp_path):
    gdir = tmp_path / "benchmarks" / "results" / "gates" / "194003"
    gdir.mkdir(parents=True, exist_ok=True)
    (gdir / "pytest.json").write_text(json.dumps({"passed": 447}), encoding="utf-8")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0, 0]


def test_a_no_gate_artifact_without_a_test_suite_is_silent(tmp_path):
    _gate(tmp_path, "194003", suite=False)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0, 0]


def test_the_warning_names_the_gate_the_quoted_count_and_the_recorded_one(tmp_path):
    _gate(tmp_path, "194003", passed=1194, raw="447 passed in 512.9s")
    rep, _ = _scan(tmp_path)
    assert "194003" in rep[0]["msg"]
    assert "no_gate.json" in rep[0]["msg"]
    assert "447" in rep[0]["msg"]
    assert "1194" in rep[0]["msg"]


def test_a_missing_gate_directory_is_silent(tmp_path):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    rep = []
    counts = []
    ce.check_no_gate_suite_copy(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    assert rep == []
    assert counts == [0, 0, 0, 0, 0]


def test_no_ledger_root_is_silent(tmp_path):
    _gate(tmp_path, "194003", passed=1194)
    rep = []
    counts = []
    ce.check_no_gate_suite_copy(rep, [str(tmp_path)], counts)
    assert rep == []
    assert counts == [0, 0, 0, 0, 0]


def test_only_the_artifact_that_disagrees_warns(tmp_path):
    _gate(tmp_path, "194003")
    _gate(tmp_path, "193002", passed=50, raw="48 passed in 2.0s")
    rep, counts = _scan(tmp_path)
    assert len(rep) == 1
    assert "193002" in rep[0]["msg"]
    assert counts == [2, 2, 1, 1, 0]
