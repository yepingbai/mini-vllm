"""A29: the front board's per-cycle table must be a projection of the ledger.

``index.html`` carries one row per cycle, newest first, with ``#``, ``cycle``,
``时间``, ``决策``, ``perf_index`` and ``精度``.  ``make_dashboard`` writes every
cell from ``reversed(cycles)`` and no arm read one: a board rebuilt over a
shorter run, or edited, keeps its shape and colours while asserting the wrong
cycle or the wrong verdict for every row it shows.

A29 binds the row count, the newest-first order, and each row's ordinal, run_id,
``_stamp``, ``perf_index`` (3dp) and accuracy (``exact/total``).

The page is this arm's own artifact, so a table it cannot read is a finding --
reported under its own ``A29-index-table-unreadable`` id, not merely counted.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import check_evidence as ce  # noqa: E402


def _rows():
    return [
        {"run_id": "900000", "created_at": "2026-12-01T00:50:00+0800",
         "decision": "rejected", "perf_index": 1.0},
        {"run_id": "900001", "created_at": "2026-12-02T00:51:00+0800",
         "decision": "rejected", "perf_index": 1.042, "accuracy": {"exact": 12, "total": 12}},
    ]


def _tr(n, rid, stamp="12-02 00:51", perf="1.042", acc="12/12", decision="rejected"):
    return (f'<tr id="cycle-{rid}" class="row {decision}" data-decision="{decision}">'
            f'<td class="num">{n}</td>'
            f'<td class="mono"><a href="#cycle-{rid}">{rid}</a></td>'
            f'<td class="mono muted">{stamp}</td>'
            f'<td><span class="pill">x</span></td>'
            f'<td class="num bad">{perf}</td>'
            f'<td class="num">\u2014</td><td class="num">\u2014</td><td class="num">\u2014</td>'
            f'<td class="num ">\u2014</td><td class="num">{acc}</td>'
            f'<td class="reason" title=""></td></tr>')


def _page(rows=None):
    rows = rows if rows is not None else [
        _tr(2, "900001"), _tr(1, "900000", stamp="12-01 00:50", perf="1.000", acc="\u2014")]
    return ('<table class="cycles"><thead><tr><th>#</th></tr></thead><tbody>'
            + "".join(rows) + "</tbody></table>")


def _tree(tmp_path, page=None, rows=None) -> Path:
    root = tmp_path / "benchmarks"
    (root / "ledger").mkdir(parents=True, exist_ok=True)
    for row in (rows if rows is not None else _rows()):
        (root / "ledger" / f"{row['run_id']}.json").write_text(json.dumps(row))
    dash = root / "results" / "dashboard"
    dash.mkdir(parents=True, exist_ok=True)
    (dash / "index.html").write_text(page if page is not None else _page())
    return root


def _scan(tree: Path):
    rep, counts = [], []
    ce.check_index_table(rep, [str(tree)], counts)
    return rep, counts


def test_a_table_written_from_the_ledger_is_bound(tmp_path):
    rep, counts = _scan(_tree(tmp_path))

    assert rep == []
    assert counts[1] == 2
    assert counts[2] == counts[3] == 11
    assert counts[4] == 0


def test_a_row_missing_from_the_table_is_reported(tmp_path):
    rep, counts = _scan(_tree(tmp_path, page=_page([_tr(2, "900001")])))

    assert len(rep) == 1
    assert rep[0]["check"] == "A29-index-table-drift"
    assert "1 row(s)" in rep[0]["msg"]


def test_a_table_in_ledger_order_instead_of_newest_first_is_reported(tmp_path):
    rep, _ = _scan(_tree(tmp_path, page=_page([
        _tr(1, "900000", stamp="12-01 00:50", perf="1.000", acc="\u2014"),
        _tr(2, "900001")])))

    assert len(rep) == 1
    assert "row 1 (900001)" in rep[0]["msg"]


def test_a_stale_perf_index_cell_is_reported(tmp_path):
    rep, _ = _scan(_tree(tmp_path, page=_page([_tr(2, "900001", perf="1.03"), 
                                               _tr(1, "900000", stamp="12-01 00:50",
                                                   perf="1.000", acc="\u2014")])))

    assert len(rep) == 1
    assert "perf_index" in rep[0]["msg"]


def test_a_stale_accuracy_cell_is_reported(tmp_path):
    rep, _ = _scan(_tree(tmp_path, page=_page([_tr(2, "900001", acc="11/12"),
                                               _tr(1, "900000", stamp="12-01 00:50",
                                                   perf="1.000", acc="\u2014")])))

    assert len(rep) == 1
    assert "accuracy" in rep[0]["msg"]


def test_a_page_without_the_table_is_unreadable(tmp_path):
    rep, counts = _scan(_tree(tmp_path, page="<html><body>none</body></html>"))

    assert [r["check"] for r in rep] == ["A29-index-table-unreadable"]
    assert counts[4] == 1


def test_a_table_without_a_tbody_is_unreadable(tmp_path):
    page = ('<table class="cycles"><thead><tr><th>#</th></tr></thead>'
            '<tr id="cycle-900001"><td>1</td></tr></table>')
    rep, counts = _scan(_tree(tmp_path, page=page))

    assert [r["check"] for r in rep] == ["A29-index-table-unreadable"]
    assert "no ``<tbody>``" in rep[0]["msg"]
    assert counts[4] == 1


def test_a_table_whose_body_has_no_rows_is_unreadable(tmp_path):
    page = ('<table class="cycles"><thead><tr><th>#</th></tr></thead>'
            "<tbody></tbody></table>")
    rep, counts = _scan(_tree(tmp_path, page=page))

    assert [r["check"] for r in rep] == ["A29-index-table-unreadable"]
    assert "no ``<tr id=\"cycle-...\">``" in rep[0]["msg"]
    assert counts[4] == 1


def test_a_page_that_cannot_be_opened_is_unreadable(tmp_path):
    tree = _tree(tmp_path)
    page = tree / "results" / "dashboard" / "index.html"
    page.chmod(0o000)
    rep, counts = _scan(tree)

    assert [r["check"] for r in rep] == ["A29-index-table-unreadable"]
    assert "could not be opened" in rep[0]["msg"]
    assert counts[4] == 1


def test_a_page_that_is_not_utf8_is_unreadable(tmp_path):
    tree = _tree(tmp_path)
    page = tree / "results" / "dashboard" / "index.html"
    page.write_bytes(b'<table class="cycles"><tbody>\xff\xfe</tbody></table>')
    rep, counts = _scan(tree)

    assert [r["check"] for r in rep] == ["A29-index-table-unreadable"]
    assert counts[4] == 1


def test_an_absent_page_stays_silent_and_uncounted(tmp_path):
    tree = _tree(tmp_path)
    (tree / "results" / "dashboard" / "index.html").unlink()
    rep, counts = _scan(tree)

    assert rep == []
    assert counts == [0, 0, 0, 0, 0]


def test_a_table_that_is_unreadable_is_not_a_drift(tmp_path):
    rep, _ = _scan(_tree(tmp_path, page="<html><body>none</body></html>"))

    assert "A29-index-table-drift" not in [r["check"] for r in rep]

def test_a_ledger_directory_that_cannot_be_listed_is_counted_not_reported(tmp_path):
    tree = _tree(tmp_path)
    ledger = tree / "ledger"
    for f in ledger.iterdir():
        f.unlink()
    ledger.rmdir()
    ledger.write_text("not a directory")
    rep, counts = _scan(tree)

    assert rep == []
    assert counts[4] == 1
