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
import os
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

    assert len(rep) == 1
    assert rep[0]["check"] == "A27-index-board-unreadable"
    assert counts[3] == 1
    assert counts[1] == 0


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


# --------------------------------------------------------------------------
# The three surfaces this arm owns: anything the board itself cannot be read
# *from* is a finding.  Everything behind it belongs to another arm, and is
# counted without being billed twice.
# --------------------------------------------------------------------------


def test_a_page_that_cannot_be_opened_is_a_finding(tmp_path):
    tree = _tree(tmp_path)
    ipath = tree / "results" / "dashboard" / "index.html"
    ipath.unlink()
    ipath.mkdir()  # a directory where the page should be: exists, unopenable

    rep, counts = _scan(tree)

    assert len(rep) == 1
    assert rep[0]["check"] == "A27-index-board-unreadable"
    assert "cannot be opened" in rep[0]["msg"]
    assert counts[3] == 1


def test_a_strip_with_too_few_cells_is_a_finding_not_a_binding(tmp_path):
    # Five cells is the minimum: four cells used to let the commit cell slide
    # into the accepted/total slot and be reported as a pair drift.
    board = '<section class="kpis">' + "".join(
        _cell(v) for v in ("2.837×", "16.4 tok/s", "82.4 tok/s", "902 ms")) + "</section>"
    rep, counts = _scan(_tree(tmp_path, board=board))

    assert len(rep) == 1
    assert rep[0]["check"] == "A27-index-board-unreadable"
    assert "4 kpi-value cell(s)" in rep[0]["msg"]
    assert counts[1] == 0
    assert counts[3] == 1


def test_an_absent_page_stays_silent(tmp_path):
    # A repo without a generated board has nothing to accuse; the ledger tests
    # build exactly such trees.
    tree = _tree(tmp_path)
    (tree / "results" / "dashboard" / "index.html").unlink()

    rep, counts = _scan(tree)

    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_an_absent_versions_root_stays_silent(tmp_path):
    tree = _tree(tmp_path, board=_board(cum="—", pair="0 / 1"))
    import shutil

    shutil.rmtree(tree / "results" / "versions")

    rep, counts = _scan(tree)

    assert rep == []
    assert counts[3] == 0


def test_an_unlistable_ledger_dir_is_counted_not_accused(tmp_path, monkeypatch):
    tree = _tree(tmp_path)
    ledger = tree / "ledger"
    real = ce.os.listdir

    def boom(path):
        if os.path.abspath(str(path)) == os.path.abspath(str(ledger)):
            raise OSError("permission denied")
        return real(path)

    monkeypatch.setattr(ce.os, "listdir", boom)

    rep, counts = _scan(tree)

    assert rep == []
    assert counts[3] == 1


def test_an_unlistable_versions_root_is_counted_not_accused(tmp_path, monkeypatch):
    # Without the guard ``bundles`` collapses to ``[]`` and a correct board's
    # ``2.837×`` is compared against ``—`` while ``1 / 1`` becomes ``0 / 1``:
    # two drifts the board never had.
    tree = _tree(tmp_path)
    vroot = tree / "results" / "versions"
    real = ce.os.listdir

    def boom(path):
        if os.path.abspath(str(path)) == os.path.abspath(str(vroot)):
            raise OSError("permission denied")
        return real(path)

    monkeypatch.setattr(ce.os, "listdir", boom)

    rep, counts = _scan(tree)

    assert rep == []
    assert counts[3] == 1


def test_one_unparsable_row_is_counted_and_skips_the_dependent_cells(tmp_path):
    # The board was written when the archive held three rows; one row is now
    # unreadable, so the pair and every cell derived from "the newest row"
    # are skipped rather than compared against a short archive.
    rows = [_row("900001", "2026-12-03T00:55:53+0800"),
            _row("900002", "2026-12-03T01:00:00+0800")]
    tree = _tree(tmp_path, board=_board(pair="1 / 3", b1="17.0 tok/s"), rows=rows)
    (tree / "ledger" / "900003.json").write_text("{oops")

    rep, counts = _scan(tree)

    assert rep == []
    assert counts[3] == 1


def test_a_non_object_row_is_counted_and_skips_the_dependent_cells(tmp_path):
    tree = _tree(tmp_path, board=_board(pair="1 / 2"))
    (tree / "ledger" / "900002.json").write_text("[]")

    rep, counts = _scan(tree)

    assert rep == []
    assert counts[3] == 1


def test_an_unparsable_manifest_is_counted_not_accused(tmp_path):
    tree = _tree(tmp_path)
    (tree / "results" / "versions" / "v001" / "manifest.json").write_text("{oops")

    rep, counts = _scan(tree)

    assert rep == []
    assert counts[3] == 1


def test_a_non_object_manifest_is_counted_not_accused(tmp_path):
    tree = _tree(tmp_path)
    (tree / "results" / "versions" / "v001" / "manifest.json").write_text("[]")

    rep, counts = _scan(tree)

    assert rep == []
    assert counts[3] == 1


def test_a_manifest_without_a_numeric_cumulative_is_counted_not_accused(tmp_path):
    tree = _tree(tmp_path)
    (tree / "results" / "versions" / "v001" / "manifest.json").write_text(
        json.dumps({"run_id": "900001"}))

    rep, counts = _scan(tree)

    assert rep == []
    assert counts[3] == 1
