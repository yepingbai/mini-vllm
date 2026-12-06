"""A306 -- a ledger row's created_at must name the offset it was written in."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _row(value, key="created_at"):
    return {"run_id": "000000", key: value}


def _repo(tmp_path, rows):
    root = tmp_path / "repo"
    ledger = root / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    for name, body in rows.items():
        target = ledger / name
        target.write_text(body if isinstance(body, str) else json.dumps(body), encoding="utf-8")
    return str(ledger / "x.json")


def _scan(tmp_path, rows):
    rep = []
    counts = []
    ce.check_ledger_timestamp(rep, [_repo(tmp_path, rows)], counts)
    return rep, counts


def test_an_offset_carrying_row_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, {"1.json": _row("2026-12-06T10:52:00+0800")})
    assert counts == [1, 1, 0]
    assert rep == []


def test_a_row_without_an_offset_warns(tmp_path):
    rep, counts = _scan(tmp_path, {"1.json": _row("2026-11-30T08:52:29")})
    assert counts == [1, 0, 1]
    assert len(rep) == 1
    assert rep[0]["check"] == "A306-ledger-timestamp"
    assert rep[0]["level"] == "WARN"
    assert rep[0]["line"] == ":1"
    assert "2026-11-30T08:52:29" in rep[0]["msg"]


def test_a_zulu_suffix_names_the_offset(tmp_path):
    rep, counts = _scan(tmp_path, {"1.json": _row("2026-12-06T02:52:00Z")})
    assert counts == [1, 1, 0]
    assert rep == []


def test_a_negative_offset_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, {"1.json": _row("2026-12-06T10:52:00-0500")})
    assert counts == [1, 1, 0]
    assert rep == []


def test_a_non_string_stamp_warns(tmp_path):
    rep, counts = _scan(tmp_path, {"1.json": _row(1765000000)})
    assert counts == [1, 0, 1]


def test_an_unparseable_stamp_warns(tmp_path):
    rep, counts = _scan(tmp_path, {"1.json": _row("not a timestamp")})
    assert counts == [1, 0, 1]
    assert "not a timestamp" in rep[0]["msg"]


def test_a_row_that_makes_no_claim_is_skipped(tmp_path):
    rep, counts = _scan(tmp_path, {"1.json": {"run_id": "000000"}})
    assert counts == [0, 0, 0]
    assert rep == []


def test_each_row_is_read_on_its_own(tmp_path):
    rows = {"1.json": _row("2026-12-06T10:52:00+0800"),
            "2.json": _row("2026-12-06T10:53:00")}
    rep, counts = _scan(tmp_path, rows)
    assert counts == [2, 1, 1]
    assert len(rep) == 1


def test_a_json_list_is_not_a_row(tmp_path):
    rep, counts = _scan(tmp_path, {"1.json": [1, 2, 3]})
    assert counts == [0, 0, 0]
    assert rep == []


def test_an_unreadable_row_is_skipped(tmp_path):
    rep, counts = _scan(tmp_path, {"1.json": "{not json"})
    assert counts == [0, 0, 0]
    assert rep == []


def test_a_non_json_file_is_not_a_row(tmp_path):
    rep, counts = _scan(tmp_path, {"notes.txt": "hello"})
    assert counts == [0, 0, 0]
    assert rep == []


def test_the_report_names_the_row_file(tmp_path):
    rep, _counts = _scan(tmp_path, {"1.json": _row("2026-11-30T08:52:29")})
    assert rep[0]["path"].endswith("benchmarks/ledger/1.json")


def test_the_counts_are_reset_between_runs(tmp_path):
    counts = [9, 9, 9]
    rep = []
    ce.check_ledger_timestamp(rep, [_repo(tmp_path, {"1.json": _row("2026-11-30T08:52:29")})], counts)
    first = list(counts)
    ce.check_ledger_timestamp(rep, [_repo(tmp_path, {"1.json": _row("2026-11-30T08:52:29")})], counts)
    assert first == [1, 0, 1]
    assert counts == [1, 0, 1]


def test_no_ledger_root_reads_nothing(tmp_path):
    rep = []
    counts = []
    ce.check_ledger_timestamp(rep, [str(tmp_path / "nowhere" / "x.json")], counts)
    assert counts == [0, 0, 0]
    assert rep == []
