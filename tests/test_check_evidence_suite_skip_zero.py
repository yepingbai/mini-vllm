"""A249 -- a shipped suite artifact must report zero skipped and zero errored tests."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _repo(tmp_path, files):
    root = tmp_path / "repo"
    (root / "benchmarks" / "ledger").mkdir(parents=True)
    gates = root / "benchmarks" / "results" / "gates"
    gates.mkdir(parents=True)
    for name, data in files.items():
        d = gates / name
        d.mkdir()
        with open(d / "pytest.json", "w", encoding="utf-8") as f:
            json.dump(data, f)
    return str(root / "benchmarks" / "ledger" / "x.json")


def _scan(tmp_path, files):
    rep = []
    counts = []
    ce.check_suite_skip_zero(rep, [_repo(tmp_path, files)], counts)
    return rep, counts


def test_counts_start_at_zero(tmp_path):
    rep, counts = _scan(tmp_path, {})
    assert counts == [0, 0, 0, 0, 0, 0]
    assert rep == []


def test_zero_skips_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"skipped": 0}})
    assert counts == [1, 1, 0, 0, 0, 0]
    assert rep == []


def test_zero_errors_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"errors": 0}})
    assert counts == [0, 0, 0, 1, 1, 0]
    assert rep == []


def test_skips_warn(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"skipped": 7}})
    assert counts == [1, 0, 1, 0, 0, 0]
    assert len(rep) == 1
    assert rep[0]["check"] == "A249-suite-skip-zero"
    assert rep[0]["level"] == "WARN"


def test_errors_warn(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"errors": 2}})
    assert counts == [0, 0, 0, 1, 0, 1]
    assert len(rep) == 1


def test_message_names_the_field_and_value(tmp_path):
    rep, _ = _scan(tmp_path, {"a": {"skipped": 7}})
    assert "skipped=7" in rep[0]["msg"]


def test_message_points_at_the_artifact(tmp_path):
    rep, _ = _scan(tmp_path, {"a": {"skipped": 7}})
    assert rep[0]["path"].endswith(os.path.join("gates", "a", "pytest.json"))


def test_missing_fields_make_no_claim(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"passed": 100}})
    assert counts == [0, 0, 0, 0, 0, 0]
    assert rep == []


def test_null_skips_warn(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"skipped": None}})
    assert counts == [1, 0, 1, 0, 0, 0]
    assert len(rep) == 1


def test_string_zero_warns(tmp_path):
    # "0" is what a serialiser emits for a string field; the counter must be a number.
    rep, counts = _scan(tmp_path, {"a": {"skipped": "0"}})
    assert counts == [1, 0, 1, 0, 0, 0]


def test_both_fields_judged_alone(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"skipped": 0, "errors": 1}})
    assert counts == [1, 1, 0, 1, 0, 1]
    assert len(rep) == 1
    assert "errors=1" in rep[0]["msg"]


def test_each_artifact_judged_alone(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"skipped": 1}, "b": {"skipped": 2}})
    assert counts == [2, 0, 2, 0, 0, 0]
    assert {r["cycle"] for r in rep} == {"a", "b"}


def test_missing_ledger_root_is_silent(tmp_path):
    rep = []
    counts = []
    ce.check_suite_skip_zero(rep, [str(tmp_path / "nope.json")], counts)
    assert counts == [0, 0, 0, 0, 0, 0]
    assert rep == []


def test_missing_gate_root_is_silent(tmp_path):
    root = tmp_path / "repo"
    (root / "benchmarks" / "ledger").mkdir(parents=True)
    rep = []
    counts = []
    ce.check_suite_skip_zero(rep, [str(root / "benchmarks" / "ledger" / "x.json")], counts)
    assert counts == [0, 0, 0, 0, 0, 0]
    assert rep == []
