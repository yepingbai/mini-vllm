"""A255 -- a suite artifact's summary line must be a line of its own raw output."""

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
    ce.check_suite_summary_quote(rep, [_repo(tmp_path, files)], counts)
    return rep, counts


def test_counts_start_at_zero(tmp_path):
    rep, counts = _scan(tmp_path, {})
    assert counts == [0, 0, 0]
    assert rep == []


def test_quoted_line_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"summary": "100 passed", "raw": "... 100 passed in 3s"}})
    assert counts == [1, 1, 0]
    assert rep == []


def test_absent_summary_makes_no_claim(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"raw": "100 passed"}})
    assert counts == [0, 0, 0]
    assert rep == []


def test_absent_raw_makes_no_claim(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"summary": "100 passed"}})
    assert counts == [0, 0, 0]
    assert rep == []


def test_other_wording_warns(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"summary": "101 passed", "raw": "100 passed in 3s"}})
    assert counts == [1, 0, 1]
    assert len(rep) == 1
    assert rep[0]["check"] == "A255-suite-summary-quote"
    assert rep[0]["level"] == "WARN"


def test_message_names_the_quote(tmp_path):
    rep, _ = _scan(tmp_path, {"a": {"summary": "101 passed", "raw": "100 passed"}})
    assert "101 passed" in rep[0]["msg"]


def test_message_points_at_the_artifact(tmp_path):
    rep, _ = _scan(tmp_path, {"a": {"summary": "101 passed", "raw": "100 passed"}})
    assert rep[0]["path"].endswith(os.path.join("gates", "a", "pytest.json"))


def test_whitespace_around_quote_is_ignored(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"summary": "  100 passed  ", "raw": "log\n100 passed in 3s"}})
    assert counts == [1, 1, 0]


def test_empty_summary_is_skipped(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"summary": "   ", "raw": "100 passed"}})
    assert counts == [0, 0, 0]


def test_non_text_summary_is_skipped(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"summary": 100, "raw": "100 passed"}})
    assert counts == [0, 0, 0]


def test_non_text_raw_is_skipped(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"summary": "100 passed", "raw": ["100 passed"]}})
    assert counts == [0, 0, 0]


def test_each_artifact_judged_alone(tmp_path):
    rep, counts = _scan(tmp_path, {"a": {"summary": "100 passed", "raw": "100 passed"},
                                   "b": {"summary": "9 passed", "raw": "100 passed"}})
    assert counts == [2, 1, 1]
    assert {r["cycle"] for r in rep} == {"b"}


def test_substring_of_a_different_line_still_counts(tmp_path):
    # The claim is that raw contains the words; the arm compares text, not line numbers.
    rep, counts = _scan(tmp_path, {"a": {"summary": "5 passed, 1 skipped", "raw": "x 5 passed, 1 skipped y"}})
    assert counts == [1, 1, 0]


def test_missing_ledger_root_is_silent(tmp_path):
    rep = []
    counts = []
    ce.check_suite_summary_quote(rep, [str(tmp_path / "nope.json")], counts)
    assert counts == [0, 0, 0]
    assert rep == []
