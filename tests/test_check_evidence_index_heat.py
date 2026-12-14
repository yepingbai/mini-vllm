"""A28: the front board's cycle axis must be a projection of the ledger.

The heat table under the headline strip labels each column with an ordinal, a
run_id and a ``MM-DD HH:MM`` stamp, all three derived by ``make_dashboard`` from
``enumerate(entries, start=1)`` and ``_stamp(created_at)``.  A board built from a
shorter or reordered run of the ledger would still render -- every cell keeps its
colour -- and would quietly relabel which cycle each column belongs to.

A28 binds the shown window (``min(40, rows)``), every header's run_id, its stamp
and its 1-based global ordinal.  A board whose heat table is absent, unclosed or
headerless is the axis itself being unreadable, which this arm owns and reports
as ``A28-index-heat-unreadable``; a page that cannot be decoded at all is A27's
finding and this arm only counts it.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import check_evidence as ce  # noqa: E402


def _rows(n=3):
    return [{"run_id": f"90000{i}", "created_at": f"2026-12-0{i + 1}T00:5{i}:00+0800",
             "decision": "rejected"} for i in range(n)]


def _head(cells):
    """One header cell per (ordinal, run_id, stamp)."""
    th = "".join(f'<th title="{rid} \u00b7 {stamp}">#{n}</th>' for n, rid, stamp in cells)
    return f'<table class="heat"><thead><tr><th></th>{th}</tr></thead><tbody></tbody></table>'


def _page(cells=None):
    cells = cells if cells is not None else [
        (1, "900000", "12-01 00:50"), (2, "900001", "12-02 00:51"),
        (3, "900002", "12-03 00:52")]
    return '<section class="kpis"></section>' + _head(cells)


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
    ce.check_index_heat(rep, [str(tree)], counts)
    return rep, counts


def test_an_axis_written_from_the_ledger_is_bound(tmp_path):
    rep, counts = _scan(_tree(tmp_path))

    assert rep == []
    assert counts[0] == 1
    assert counts[1] == 3
    assert counts[2] == counts[3] == 3
    assert counts[4] == 0


def test_a_regenerated_axis_over_fewer_rows_is_reported(tmp_path):
    rep, counts = _scan(_tree(tmp_path, page=_page([
        (1, "900001", "12-02 00:51"), (2, "900002", "12-03 00:52")])))

    assert len(rep) == 1
    assert rep[0]["check"] == "A28-index-heat-drift"
    assert "2 column(s)" in rep[0]["msg"]


def test_a_relabelled_column_is_reported(tmp_path):
    rep, _ = _scan(_tree(tmp_path, page=_page([
        (1, "900000", "12-01 00:50"), (2, "900002", "12-02 00:51"),
        (3, "900001", "12-03 00:52")])))

    assert len(rep) == 1
    assert "column 2" in rep[0]["msg"]


def test_a_stale_ordinal_is_reported_even_when_ids_match(tmp_path):
    rep, _ = _scan(_tree(tmp_path, page=_page([
        (7, "900000", "12-01 00:50"), (8, "900001", "12-02 00:51"),
        (9, "900002", "12-03 00:52")])))

    assert len(rep) == 1
    assert "#7" in rep[0]["msg"]


def test_a_stale_stamp_is_reported(tmp_path):
    rep, _ = _scan(_tree(tmp_path, page=_page([
        (1, "900000", "12-01 00:50"), (2, "900001", "12-02 00:51"),
        (3, "900002", "12-03 23:59")])))

    assert len(rep) == 1
    assert "column 3" in rep[0]["msg"]


def test_a_page_without_a_heat_table_is_a_finding(tmp_path):
    """The axis is this arm's own artifact, so losing it is reportable, not a skip."""
    rep, counts = _scan(_tree(tmp_path, page="<html><body>none</body></html>"))

    assert [r["check"] for r in rep] == ["A28-index-heat-unreadable"]
    assert counts[4] == 1
