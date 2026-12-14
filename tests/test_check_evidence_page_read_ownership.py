"""A27 owns ``index.html``: a page nobody can decode is one defect, not eight.

Eight arms in ``check_evidence`` open the same generated page,
``benchmarks/results/dashboard/index.html``.  A page that is on disk but is not
UTF-8 used to be unrepresentable to seven of them: six raised
``UnicodeDecodeError`` straight out of their ``except OSError`` guards, which
aborts the whole audit before any report is rendered, and two had already been
taught to survive it.  The file is one artifact and the defect is one defect, so
the rule is now the same for the whole family:

* A27 -- the arm whose own artifact the headline strip is -- **reports** it
  (``A27-index-board-unreadable``);
* A29 already did the same for its own table (``A29-index-table-unreadable``);
* the other six **abstain and count** the page as unreadable, adding no third
  id for the same bytes.

The success path must be untouched: a page that decodes is analysed exactly as
before, and no arm may start calling a readable page unreadable.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import check_evidence as ce  # noqa: E402


# --------------------------------------------------------------------------
# Fixtures: a minimal archive whose page carries every table the eight readers
# look for, so the only reason any of them can fail is the encoding.
# --------------------------------------------------------------------------

_ROWS = [
    {"run_id": "900000", "created_at": "2026-12-01T00:50:00+0800",
     "decision": "rejected"},
    {"run_id": "900001", "created_at": "2026-12-02T00:51:00+0800",
     "decision": "rejected"},
    {"run_id": "900002", "created_at": "2026-12-03T00:52:00+0800",
     "decision": "rejected"},
]


def _page(extra: str = "") -> str:
    head = "".join(
        f'<th title="{r["run_id"]} \u00b7 12-0{i + 1} 00:5{i}">#{i + 1}</th>'
        for i, r in enumerate(_ROWS))
    return (
        '<section class="kpis">'
        '<div class="kpi-value">2.837\u00d7</div>'
        '<div class="kpi-value">16.4 tok/s</div>'
        '<div class="kpi-value">82.4 tok/s</div>'
        '<div class="kpi-value">902 ms</div>'
        '<div class="kpi-value">2 / 3</div>'
        "</section>"
        f'<table class="heat"><thead><tr><th></th>{head}</tr></thead>'
        "<tbody></tbody></table>"
        '<table class="cycles"><thead><tr><th>run</th></tr></thead>'
        "<tbody></tbody></table>" + extra)


def _tree(tmp_path, raw: bytes | None = None) -> Path:
    root = tmp_path / "benchmarks"
    (root / "ledger").mkdir(parents=True, exist_ok=True)
    for row in _ROWS:
        (root / "ledger" / f"{row['run_id']}.json").write_text(json.dumps(row))
    dash = root / "results" / "dashboard"
    dash.mkdir(parents=True, exist_ok=True)
    # A byte sequence that is on disk, is not a directory, and cannot be
    # decoded as UTF-8: the exact shape a half-written or latin-1 page has.
    (dash / "index.html").write_bytes(
        raw if raw is not None else _page().encode("utf-8") + b"<!-- \xff\xfe -->")
    return root


# Each entry: reader, counts position that bills an unreadable page, and the id
# this reader owns for the page (None when it abstains and only counts).
_READERS = [
    (ce.check_index_board, 3, "A27-index-board-unreadable"),
    (ce.check_index_heat, 4, None),
    (ce.check_index_table, 4, "A29-index-table-unreadable"),
    (ce.check_index_table_ranges, 4, None),
    (ce.check_index_table_cv_reason, 4, None),
    (ce.check_index_heat_cells, 4, None),
    (ce.check_index_heat_decisions, 4, None),
    (ce.check_index_timeline, 4, None),
]


def _scan(fn, tree):
    rep, counts = [], []
    fn(rep, [str(tree)], counts)
    return rep, counts


# --------------------------------------------------------------------------
# The defect: one undecodable page, and every reader survives it.
# --------------------------------------------------------------------------


@pytest.mark.parametrize("fn,slot,owner", _READERS,
                         ids=[f.__name__.replace("check_index_", "")
                              for f, _, _ in _READERS])
def test_a_page_that_is_not_utf8_never_raises(tmp_path, fn, slot, owner):
    tree = _tree(tmp_path)

    rep, counts = _scan(fn, tree)

    assert counts[slot] == 1, "the unreadable page must still be counted"
    if owner is not None:
        assert [r["check"] for r in rep] == [owner]
    else:
        assert rep == [], "a page another arm bills must not be billed again"


def test_the_board_owner_names_the_encoding(tmp_path):
    # The one message a maintainer reads first must say why, not just "broken".
    rep, _ = _scan(ce.check_index_board, _tree(tmp_path))

    assert "not UTF-8" in rep[0]["msg"]
    assert "UnicodeDecodeError" in rep[0]["msg"]


def test_the_whole_family_bills_one_undecodable_page_exactly_once(tmp_path):
    # Dispatch order, one shared report: this is what the audit actually does.
    tree = _tree(tmp_path)
    rep, counts = [], {}
    for fn, _, _ in _READERS:
        counts[fn.__name__] = []

    for fn, _, _ in _READERS:
        fn(rep, [str(tree)], counts[fn.__name__])

    # Two owned surfaces, two ids -- the round added no third.
    assert [r["check"] for r in rep] == ["A27-index-board-unreadable",
                                         "A29-index-table-unreadable"]
    # A29 and A35 already reported/counted decode failures before this round;
    # neither may have started reporting an id of its own.
    assert counts["check_index_table"][4] == 1
    assert counts["check_index_timeline"][4] == 1
    for fn, slot, _ in _READERS:
        if fn in (ce.check_index_board,):
            assert counts[fn.__name__][3] == 1
        else:
            assert counts[fn.__name__][slot] == 1


def test_the_real_page_still_reads_as_before():
    # The success path, checked against the page this repo actually ships: no
    # arm may raise, and no arm may call a decodable page unreadable.  (The
    # skeleton fixture above cannot carry this property -- its empty tables
    # make several arms abstain for content reasons unrelated to encoding.)
    tree = ROOT / "benchmarks"
    for fn, _, _ in _READERS:
        rep, _counts = _scan(fn, tree)
        assert not [r for r in rep if "unreadable" in r["check"]], fn.__name__
