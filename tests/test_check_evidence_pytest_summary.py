"""A219 -- the pytest summary a gate artifact quotes must be the run it records."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce

BASE = {
    "baseline": 3129,
    "command": "python -m pytest -q",
    "errors": 0,
    "failed": 0,
    "new_tests": 12,
    "note": "12 new tests",
    "passed": 3141,
    "raw": "3141 passed, 1 warning in 181.08s",
    "skipped": 0,
}


def _payload(tmp_path, over=None, name="162002", drop=()):
    gdir = tmp_path / "benchmarks" / "results" / "gates" / name
    gdir.mkdir(parents=True, exist_ok=True)
    payload = dict(BASE)
    payload.update(over or {})
    for key in drop:
        payload.pop(key, None)
    (gdir / "pytest.json").write_text(json.dumps(payload), encoding="utf-8")


def _write(tmp_path, text, name="162002"):
    gdir = tmp_path / "benchmarks" / "results" / "gates" / name
    gdir.mkdir(parents=True, exist_ok=True)
    (gdir / "pytest.json").write_text(text, encoding="utf-8")


def _scan(tmp_path, ledger=True):
    if ledger:
        (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    rep = []
    counts = []
    ce.check_pytest_summary_copy(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_summary_that_names_the_recorded_run_is_clean(tmp_path):
    _payload(tmp_path)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 2, 2, 0]


def test_a_file_that_records_no_failed_count_compares_the_passed_one(tmp_path):
    _payload(tmp_path, drop=("failed",))
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 1, 0]


def test_a_passed_count_the_line_does_not_name_fires(tmp_path):
    _payload(tmp_path, over={"raw": "3100 passed, 1 warning in 181.08s"})
    rep, counts = _scan(tmp_path)
    assert counts == [1, 2, 1, 1]
    assert rep[0]["check"] == "A219-pytest-summary"
    assert rep[0]["level"] == "WARN"
    assert "the quoted summary names 3100 passed but the file records 3141" in rep[0]["msg"]


def test_a_failure_the_line_names_and_the_file_does_not_fires(tmp_path):
    _payload(tmp_path, over={"passed": 3140, "raw": "1 failed, 3140 passed, 1 warning in 181.08s"})
    rep, counts = _scan(tmp_path)
    assert counts == [1, 2, 1, 1]
    assert "the quoted summary names 1 failed but the file records 0" in rep[0]["msg"]


def test_a_failure_both_sides_name_is_clean(tmp_path):
    _payload(tmp_path, over={"failed": 1, "passed": 3140,
              "raw": "1 failed, 3140 passed, 1 warning in 181.08s"})
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 2, 2, 0]


def test_a_line_that_names_no_passed_count_fires(tmp_path):
    _payload(tmp_path, over={"raw": "all green"})
    rep, counts = _scan(tmp_path)
    assert counts == [1, 0, 0, 1]
    assert "the quoted summary names no passed count" in rep[0]["msg"]


def test_a_file_with_no_quoted_summary_is_left_alone(tmp_path):
    _payload(tmp_path, drop=("raw",))
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_raw_field_that_is_not_a_string_is_left_alone(tmp_path):
    _payload(tmp_path, over={"raw": ["3141 passed"]})
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_an_unreadable_artifact_is_skipped(tmp_path):
    _write(tmp_path, "{not json")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_gate_dir_without_a_pytest_artifact_is_skipped(tmp_path):
    gdir = tmp_path / "benchmarks" / "results" / "gates" / "162003"
    gdir.mkdir(parents=True, exist_ok=True)
    (gdir / "no_gate.json").write_text("{}", encoding="utf-8")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_one_drifting_row_among_two_is_counted_once(tmp_path):
    _payload(tmp_path, name="162002")
    _payload(tmp_path, name="161001-r2",
             over={"failed": 2, "raw": "3141 passed, 1 warning in 181.08s"})
    rep, counts = _scan(tmp_path)
    assert counts == [2, 4, 3, 1]
    assert len(rep) == 1


def test_a_failed_field_the_file_holds_as_null_fires(tmp_path):
    _payload(tmp_path, over={"failed": None})
    rep, counts = _scan(tmp_path)
    assert counts == [1, 1, 1, 1]
    assert "the file records no failed count to compare" in rep[0]["msg"]


def test_the_warning_names_the_artifact_and_the_line_it_quotes(tmp_path):
    _payload(tmp_path, over={"raw": "3000 passed, 1 warning in 181.08s"})
    rep, _ = _scan(tmp_path)
    assert rep[0]["path"].endswith(os.path.join("gates", "162002", "pytest.json"))
    assert rep[0]["line"]
    assert "immutable" in rep[0]["msg"]
