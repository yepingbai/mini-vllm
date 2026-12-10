"""A27: the front board's headline strip must be a projection of the archive.

``benchmarks/results/dashboard/index.html`` is the page a reader opens first and
``make_dashboard`` fills its six ``kpi-value`` cells from the build model.  A21
binds the same strip on each version card page, but nothing parsed the front
board, so the page a reader meets first was the one page whose numbers had no
witness.

A27 re-derives five cells: the cumulative chain from the newest bundle, the
accepted/total pair from bundle and ledger counts, and B1/B8/prefill from the
newest *accepted* ledger row (the newest row that measured anything only when
the archive has no accepted row), using make_dashboard's own number rule.  The
sixth cell names the publish commit; its witness is git, not the archive, so it
stays unbound by design.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import check_evidence as ce  # noqa: E402


def _row(run_id, created_at, b1=16.4, b8=82.4, pf=902.0, decision="rejected"):
    cases = {}
    if b1 is not None:
        cases["decode_b1"] = {"candidate": {"primary_tok_s": b1}}
    if b8 is not None:
        cases["decode_b8"] = {"candidate": {"primary_tok_s": b8}}
    if pf is not None:
        cases["prefill_512"] = {"candidate": {"ttft_p50_ms": pf}}
    return {"run_id": run_id, "created_at": created_at, "decision": decision,
            "metrics": cases}


def _cell(value, delta=""):
    return f'<div class="kpi"><div class="kpi-label">x</div><div class="kpi-value">{value}{delta}</div></div>'


def _board(cum="2.837×", b1="16.4 tok/s", b8="82.4 tok/s", pf="902 ms",
           pair="1 / 1", sha="aac76c0f"):
    cells = [
        _cell(cum),
        _cell(b1, '<span class="delta up">+198.9% vs #1</span>'),
        _cell(b8, '<span class="delta up">+115.6% vs #1</span>'),
        _cell(pf, '<span class="delta up">-35.0% vs #1</span>'),
        _cell(pair),
        _cell(sha),
    ]
    return '<section class="kpis">' + "".join(cells) + "</section>"


def _tree(tmp_path, board=None, rows=None, cumulative=2.837) -> Path:
    root = tmp_path / "benchmarks"
    (root / "ledger").mkdir(parents=True, exist_ok=True)
    rows = rows if rows is not None else [
        _row("900001", "2026-12-03T00:55:53+0800"),
    ]
    for row in rows:
        (root / "ledger" / f"{row['run_id']}.json").write_text(json.dumps(row))
    dash = root / "results" / "dashboard"
    dash.mkdir(parents=True, exist_ok=True)
    (dash / "index.html").write_text(board if board is not None else _board())
    vdir = root / "results" / "versions" / "v001"
    vdir.mkdir(parents=True, exist_ok=True)
    (vdir / "manifest.json").write_text(json.dumps(
        {"run_id": "900001", "created_at": "2026-12-03T00:55:53+0800",
         "cumulative": cumulative}))
    return root


def _scan(tree: Path):
    rep, counts = [], []
    ce.check_index_board(rep, [str(tree)], counts)
    return rep, counts


def test_a_board_written_from_the_archive_is_bound(tmp_path):
    rep, counts = _scan(_tree(tmp_path))

    assert rep == []
    assert counts[0] == 1
    assert counts[1] == counts[2] == 5
    assert counts[3] == 0


def test_a_stale_cumulative_cell_is_reported(tmp_path):
    rep, _ = _scan(_tree(tmp_path, board=_board(cum="2.800×")))

    assert len(rep) == 1
    assert rep[0]["check"] == "A27-index-board-drift"
    assert "cumulative" in rep[0]["msg"]


def test_a_stale_decode_cell_is_reported(tmp_path):
    rep, _ = _scan(_tree(tmp_path, board=_board(b1="15.0 tok/s")))

    assert len(rep) == 1
    assert "B1 decode" in rep[0]["msg"]


def test_a_stale_pair_cell_follows_the_bundle_and_row_counts(tmp_path):
    rows = [_row("900001", "2026-12-03T00:55:53+0800"),
            _row("900002", "2026-12-03T01:00:00+0800")]
    rep, _ = _scan(_tree(tmp_path, board=_board(pair="1 / 9"), rows=rows))

    assert len(rep) == 1
    assert "accepted / total" in rep[0]["msg"]


def test_the_decode_cells_follow_the_newest_row_that_measured(tmp_path):
    # A validation-only cycle appends a row with no cases at all; the board must
    # keep reporting the last row that measured, not fall back to a dash.
    rows = [_row("900001", "2026-12-03T00:55:53+0800"),
            _row("900002", "2026-12-03T01:00:00+0800", b1=None, b8=None, pf=None)]
    rep, counts = _scan(_tree(tmp_path, board=_board(pair="1 / 2"), rows=rows))

    assert rep == []
    assert counts[2] == 5


def test_a_page_without_the_strip_is_unreadable_not_a_drift(tmp_path):
    rep, counts = _scan(_tree(tmp_path, board="<html><body>no strip</body></html>"))

    assert rep == []
    assert counts[3] == 1


def test_the_decode_cells_follow_the_newest_accepted_row_not_the_newest_measured(tmp_path):
    # The headline row is the newest *accepted* one: a later rejected
    # experiment must not be able to take the front board's cards.  Measured on
    # the committed board: newest measured is 130001 (rejected, B8 82.38) while
    # the published headline is 033005 (accepted, B8 78.76).
    rows = [_row("900001", "2026-12-03T00:55:53+0800", decision="accepted"),
            _row("900002", "2026-12-03T01:00:00+0800", b1=16.9, b8=85.1, pf=915.0)]
    rep, counts = _scan(_tree(tmp_path, board=_board(pair="1 / 2"), rows=rows))

    assert rep == []
    assert counts[2] == 5
