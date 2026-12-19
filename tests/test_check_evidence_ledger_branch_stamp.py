"""A311 -- a ledger row's branch must carry the row's own cycle stamp."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _repo(tmp_path, rows, raw=None, name="repo"):
    root = tmp_path / name
    ledger = root / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    for run, branch in rows.items():
        body = {"run_id": run, "branch": branch} if branch is not None else {"run_id": run}
        (ledger / (run + ".json")).write_text(json.dumps(body), encoding="utf-8")
    for filename, text in (raw or {}).items():
        (ledger / filename).write_text(text, encoding="utf-8")
    return str(ledger / "x.json")


def _scan(tmp_path, rows, raw=None, counts=None, name="repo"):
    path = _repo(tmp_path, rows, raw, name)
    rep = []
    counts = counts if counts is not None else []
    ce.check_ledger_branch_stamp(rep, [path], counts)
    return rep, counts


def test_a_row_whose_branch_carries_its_stamp_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, {"102101": "bench-dev-improved-102101-agent1"})
    assert counts == [1, 1, 0]
    assert rep == []


def test_a_row_naming_another_cycles_branch_warns(tmp_path):
    rep, counts = _scan(tmp_path, {"102101": "bench-dev-improved-100430-agent1"})
    assert counts == [1, 1, 1]
    assert len(rep) == 1
    assert rep[0]["check"] == "A311-ledger-branch-stamp"
    assert rep[0]["level"] == "WARN"


def test_the_warning_names_the_row_file(tmp_path):
    rep, counts = _scan(tmp_path, {"102101": "bench-dev-improved-100430-agent1"})
    assert rep[0]["path"].endswith(os.path.join("ledger", "102101.json"))
    assert rep[0]["line"] == ""


def test_the_message_names_both_stamps(tmp_path):
    rep, counts = _scan(tmp_path, {"102101": "bench-dev-improved-100430-agent1"})
    assert "100430" in rep[0]["msg"]
    assert "102101" in rep[0]["msg"]


def test_a_branch_outside_the_scheme_is_out_of_scope(tmp_path):
    rep, counts = _scan(tmp_path, {"20261130-004831": "prerelease"})
    assert counts == [1, 0, 0]
    assert rep == []


def test_a_row_with_no_branch_is_out_of_scope(tmp_path):
    rep, counts = _scan(tmp_path, {"102101": None})
    assert counts == [1, 0, 0]
    assert rep == []


def test_a_retry_suffix_on_both_sides_is_the_same_row(tmp_path):
    rep, counts = _scan(tmp_path, {"143001-r2": "bench-dev-improved-143001-agent1-r2"})
    assert counts == [1, 1, 0]
    assert rep == []


def test_a_retry_suffix_on_the_row_alone_is_the_same_row(tmp_path):
    rep, counts = _scan(tmp_path, {"143001-r2": "bench-dev-improved-143001-agent1"})
    assert counts == [1, 1, 0]
    assert rep == []


def test_a_role_suffix_on_the_branch_is_the_same_row(tmp_path):
    rep, counts = _scan(tmp_path, {"011820": "bench-dev-improved-011820-lead"})
    assert counts == [1, 1, 0]
    assert rep == []


def test_a_row_without_an_id_falls_back_to_its_filename(tmp_path):
    raw = {"102101.json": json.dumps({"branch": "bench-dev-improved-102101-agent1"})}
    rep, counts = _scan(tmp_path, {}, raw=raw)
    assert counts == [1, 1, 0]
    assert rep == []


def test_an_unreadable_row_is_not_counted_as_read(tmp_path):
    raw = {"102101.json": "{not json"}
    rep, counts = _scan(tmp_path, {}, raw=raw)
    assert counts == [0, 0, 0]
    assert rep == []


def test_a_row_that_is_not_an_object_is_skipped(tmp_path):
    raw = {"102101.json": "[]"}
    rep, counts = _scan(tmp_path, {}, raw=raw)
    assert counts == [0, 0, 0]
    assert rep == []


def test_the_counts_are_reset_at_the_start(tmp_path):
    rep, counts = _scan(tmp_path, {"102101": "bench-dev-improved-102101-agent1"},
                        counts=[9, 9, 9])
    assert counts == [1, 1, 0]


def test_two_misnamed_rows_are_both_reported(tmp_path):
    rep, counts = _scan(tmp_path, {"102101": "bench-dev-improved-100430-agent1",
                                   "103001": "bench-dev-improved-102101-agent1",
                                   "104001": "bench-dev-improved-104001-agent1"})
    assert counts == [3, 3, 2]
    assert len(rep) == 2
