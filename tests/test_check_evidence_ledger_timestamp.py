"""A306 -- a ledger row's created_at must name the offset it was written in."""

import datetime
import json
import os
import re
import sys

import pytest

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

# --- the verdict must not be a function of the interpreter -----------------
#
# ``datetime.fromisoformat`` only learned the ``%z`` spelling (``+0800``, no
# colon) and the ``Z`` suffix in 3.11.  This project declares ``>=3.10``
# (pyproject.toml:10) and runs the suite on 3.10/3.11/3.12, and every writer
# here stamps ``%z`` -- so the raw parse would accuse 1199 of the 1200
# archived rows on the 3.10 leg while the identical bytes pass on 3.11.
# These tests replay the 3.10 grammar on whatever interpreter runs them.

_TRAILING_OFFSET = re.compile(r"[+-]\d{4}$")
_REAL_FROMISOFORMAT = datetime.datetime.fromisoformat


class _Py310DateTime(datetime.datetime):
    """``fromisoformat`` as 3.10 implements it: no ``Z``, offset needs a colon."""

    @classmethod
    def fromisoformat(cls, text):
        if text[-1:] in ("Z", "z"):
            raise ValueError("3.10 fromisoformat does not know the Z suffix")
        if _TRAILING_OFFSET.search(text):
            raise ValueError("3.10 fromisoformat needs the offset colon")
        return _REAL_FROMISOFORMAT(text)


@pytest.fixture
def py310_grammar(monkeypatch):
    monkeypatch.setattr(ce.datetime, "datetime", _Py310DateTime)
    return _Py310DateTime


@pytest.mark.parametrize("stamp", [
    "2026-12-06T10:52:00+0800",
    "2026-12-06T02:52:00Z",
    "2026-12-06T10:52:00-0500",
    "2026-12-06T10:52:00+08:00",
    "2026-12-06T10:52:00-05:00",
])
def test_an_offset_carrying_row_stays_clean_under_the_310_grammar(tmp_path, py310_grammar, stamp):
    rep, counts = _scan(tmp_path, {"1.json": _row(stamp)})
    assert counts == [1, 1, 0], "%r was refused by the 3.10 grammar" % (stamp,)
    assert rep == []


@pytest.mark.parametrize("stamp", [
    "2026-11-30T08:52:29",
    "2026-11-30",
    "2026-11-30 08:52:29",
])
def test_a_row_without_an_offset_still_warns_under_the_310_grammar(tmp_path, py310_grammar, stamp):
    rep, counts = _scan(tmp_path, {"1.json": _row(stamp)})
    assert counts == [1, 0, 1]
    assert len(rep) == 1


def test_both_grammars_reach_the_same_verdict_on_every_spelling(tmp_path, monkeypatch):
    spellings = ["2026-12-06T10:52:00+0800", "2026-12-06T02:52:00Z",
                 "2026-12-06T10:52:00-0500", "2026-11-30T08:52:29",
                 "2026-11-30", "2026-11-30 08:52:29", 1765000000]
    rows = {"%d.json" % index: _row(stamp) for index, stamp in enumerate(spellings)}
    # First pass under whatever grammar this interpreter ships.
    native = _scan(tmp_path / "native", rows)[1]
    # Second pass over the same bytes with the 3.10 grammar swapped in.  The
    # swap happens inside this test (not through the fixture) so both passes
    # read the same rows; monkeypatch undoes it at teardown.
    monkeypatch.setattr(ce.datetime, "datetime", _Py310DateTime)
    monkey = _scan(tmp_path / "py310", rows)[1]
    assert native == monkey == [len(spellings), 3, 4]


# --- the pointer must land on the line that names the key ------------------
#
# A306's message is the only thing that tells a reader where to look, and the
# archive is not written compactly: of the 1201 filed rows, ``created_at`` sits
# on line 4 in 1069, on line 18 in 130, on line 27 in 1, on line 94 in 1 -- and
# on line 1 in exactly none.  The pointer used to be the constant ``:1``, i.e.
# the opening brace of the row it accuses.

def _indented_row(indent):
    return json.dumps({"schema_version": 1, "run_id": "000000",
                       "created_at": "2026-11-30T08:52:29", "branch": "b"}, indent=indent)


@pytest.mark.parametrize("indent,expected", [(None, ":1"), (1, ":4"), (2, ":4"), (4, ":4")])
def test_the_pointer_names_the_line_that_files_created_at(tmp_path, indent, expected):
    rep, counts = _scan(tmp_path, {"1.json": _indented_row(indent)})
    assert counts == [1, 0, 1]
    assert rep[0]["line"] == expected, "pointer %r, but created_at is on line %r" % (rep[0]["line"], expected)


def test_the_pointer_follows_the_key_past_the_first_three_lines(tmp_path):
    """A row that files created_at after six other members points at line 8."""
    body = {"schema_version": 1, "run_id": "000000", "branch": "b", "proposal_id": "p",
            "agent": "a", "cycle": "114026", "created_at": "2026-11-30T08:52:29"}
    rep, _counts = _scan(tmp_path, {"1.json": json.dumps(body, indent=2)})
    assert rep[0]["line"] == ":8"
