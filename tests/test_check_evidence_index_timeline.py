"""A35: the timeline strip is one pass over the ledger, newest first, linking home.

``_timeline`` renders one chip per cycle in ``reversed(cycles)``.  Each chip is a
link: ``href="#cycle-<run_id>"`` names the detail row where the cycle's numbers
live, the panel header promises "click to jump to the detail row", the chip text
is the cycle name plus its perf_index at 3dp, and ``data-tip`` restates ordinal,
run_id, decision label and the same perf_index.

A29 binds the table and A28 the heat axis; nothing read the strip between them,
so a chip pointing at a renamed or dropped row is a dead link discovered only by
clicking, and a stale strip still renders as a timeline.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import check_evidence as ce  # noqa: E402

LABELS = {"accepted": "合入", "rejected": "否决", "inconclusive": "不确定",
          "timeout": "超时", "skipped": "跳过"}
DASH = "\u2014"


def _row(run_id, decision="rejected", perf_index=1.0, created="2026-12-01T00:50:00+0800"):
    return {"run_id": run_id, "decision": decision, "perf_index": perf_index,
            "created_at": created}


def _chip(n, row):
    index = row.get("perf_index")
    perf = DASH if index is None else f"{index:.3f}"
    label = LABELS.get(row["decision"], row["decision"])
    return (f'<a class="chip {row["decision"]}" href="#cycle-{row["run_id"]}" '
            f'data-tip="#{n} {row["run_id"]} · {label} · perf_index {perf}" '
            f'style="--c:#fff"><b>{row["run_id"]}</b><span>{perf}</span></a>')


def _page(rows, chips=None):
    """Rows are in writer order (oldest first); the strip is newest first."""
    n = len(rows)
    chips = chips if chips is not None else [_chip(n - i, row)
                                                for i, row in enumerate(reversed(rows))]
    table = "".join(f'<tr id="cycle-{row["run_id"]}"><td>1</td></tr>' for row in rows)
    return ('<table class="cycles"><tbody>' + table + "</tbody></table>"
            f'<div class="chips">{"".join(chips)}</div>')


def _tree(tmp_path, page=None, rows=None) -> Path:
    rows = rows if rows is not None else [
        _row("900000", "accepted", 1.12), _row("900001", "rejected", 0.99),
        _row("900002", "inconclusive", None)]
    root = tmp_path / "benchmarks"
    (root / "ledger").mkdir(parents=True, exist_ok=True)
    for row in rows:
        (root / "ledger" / f"{row['run_id']}.json").write_text(json.dumps(row))
    dash = root / "results" / "dashboard"
    dash.mkdir(parents=True, exist_ok=True)
    (dash / "index.html").write_text(page if page is not None else _page(rows))
    return root


def _scan(tree):
    rep, counts = [], []
    ce.check_index_timeline(rep, [str(tree)], counts)
    return rep, counts


def test_matching_strip_passes(tmp_path):
    rep, counts = _scan(_tree(tmp_path))
    assert rep == []
    assert counts == [1, 3, 18, 18, 0]


def test_chip_order_is_newest_first(tmp_path):
    rows = [_row("900000", "accepted", 1.12), _row("900001", "rejected", 0.99)]
    page = _page(rows, [_chip(1, rows[0]), _chip(2, rows[1])])
    rep, _ = _scan(_tree(tmp_path, page, rows))
    assert [r["check"] for r in rep] == ["A35-index-timeline-drift"]
    assert "chip 1 (900001)" in rep[0]["msg"]


def test_dead_link_is_reported(tmp_path):
    """The href names a row id the page must define; a rename breaks the click."""
    rows = [_row("900000", "accepted", 1.12)]
    page = _page(rows, [_chip(1, rows[0])]).replace('id="cycle-900000"', 'id="cycle-900000-old"')
    rep, _ = _scan(_tree(tmp_path, page, rows))
    assert [r["check"] for r in rep] == ["A35-index-timeline-drift"]
    assert "id:" in rep[0]["msg"]


def test_tip_carries_ordinal_label_and_perf(tmp_path):
    rows = [_row("900000", "rejected", 1.0)]
    page = _page(rows, [_chip(1, rows[0])]).replace("· perf_index 1.000", "· perf_index 1.100")
    rep, _ = _scan(_tree(tmp_path, page, rows))
    assert [r["check"] for r in rep] == ["A35-index-timeline-drift"]
    assert "tip:" in rep[0]["msg"]


def test_unmeasured_cycle_prints_a_dash(tmp_path):
    rows = [_row("900000", "rejected", None)]
    page = _page(rows, [_chip(1, rows[0])]).replace("<span>—</span>", "<span>1.000</span>")
    rep, _ = _scan(_tree(tmp_path, page, rows))
    assert [r["check"] for r in rep] == ["A35-index-timeline-drift"]
    assert "perf:" in rep[0]["msg"]


def test_missing_strip_is_unreadable(tmp_path):
    """The strip is this arm's own artifact: a page without it is a finding.

    A29 binds the table and A35 the strip; "0 unreadable" in the footer used to
    be the arm's whole claim for a page whose strip was never located.
    """
    tree = _tree(tmp_path, '<table class="cycles"></table>')
    rep, counts = _scan(tree)
    assert [r["check"] for r in rep] == ["A35-index-timeline-unreadable"]
    assert rep[0]["level"] == "ERROR"
    assert "carries no" in rep[0]["msg"]
    assert counts[4] == 1
    assert counts[1] == 0


def test_a_chips_div_with_no_chip_is_unreadable_not_drift(tmp_path):
    """An empty strip over a non-empty ledger is an unlocatable strip, not 0 chips."""
    rows = [_row("900000", "accepted", 1.12), _row("900001", "rejected", 0.99)]
    tree = _tree(tmp_path, _page(rows, []), rows)
    rep, counts = _scan(tree)
    assert [r["check"] for r in rep] == ["A35-index-timeline-unreadable"]
    assert rep[0]["level"] == "ERROR"
    assert "has 0 chip(s) for" not in rep[0]["msg"]
    assert counts[1] == 0
    assert counts[4] == 1


def test_a_ledger_row_that_cannot_be_read_is_abstained_from(tmp_path):
    """A11 owns a malformed ledger row; a partial projection cannot be compared."""
    rows = [_row("900000", "accepted", 1.12), _row("900001", "rejected", 0.99)]
    tree = _tree(tmp_path, _page(rows), rows)
    (tree / "ledger" / "900000.json").write_text("{not json")
    rep, counts = _scan(tree)
    assert rep == []
    assert counts[4] == 1
    assert counts[2] == 0


def test_a_ledger_file_that_is_not_an_object_is_abstained_from(tmp_path):
    rows = [_row("900001", "rejected", 0.99)]
    tree = _tree(tmp_path, _page(rows), rows)
    (tree / "ledger" / "900000.json").write_text("[1, 2, 3]")
    rep, counts = _scan(tree)
    assert rep == []
    assert counts[4] == 1


def test_a_page_that_is_not_utf8_is_counted_not_raised(tmp_path):
    """A page A27 already bills must not be re-billed, and must not raise."""
    rows = [_row("900000", "accepted", 1.12)]
    tree = _tree(tmp_path, _page(rows), rows)
    (tree / "results" / "dashboard" / "index.html").write_bytes(b"\xff\xfe<table>")
    rep, counts = _scan(tree)
    assert rep == []
    assert counts[4] == 1


def test_a_failed_listdir_is_counted_not_reported(tmp_path, monkeypatch):
    """The ledger directory is not this arm's artifact: count once, never bill."""
    rows = [_row("900000", "accepted", 1.12)]
    tree = _tree(tmp_path, _page(rows), rows)

    def boom(_path):
        raise OSError("denied")

    monkeypatch.setattr(ce.os, "listdir", boom)
    rep, counts = _scan(tree)
    assert rep == []
    assert counts == [0, 0, 0, 0, 1]


def test_a_surplus_chip_is_named(tmp_path):
    """A chip with no ledger row behind it was silently skipped after a count complaint."""
    rows = [_row("900000", "accepted", 1.12), _row("900001", "rejected", 0.99)]
    extra = _chip(0, _row("899999", "rejected", 1.0))
    page = _page(rows, [_chip(2, rows[1]), _chip(1, rows[0]), extra])
    rep, _ = _scan(_tree(tmp_path, page, rows))
    assert [r["check"] for r in rep] == ["A35-index-timeline-drift"]
    assert "chip 3" in rep[0]["msg"]


def test_an_empty_board_stays_silent(tmp_path):
    """A board built before any cycle is not an unreadable one."""
    tree = _tree(tmp_path, _page([], []), [])
    rep, counts = _scan(tree)
    assert rep == []
    assert counts == [1, 0, 0, 0, 0]
