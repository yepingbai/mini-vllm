"""A30: the cycle table's measured cells must be re-derivable too.

A29 binds the identity and verdict columns of ``index.html``'s cycle table.  The
three cells beside them -- ``B1 tok/s``, ``B8 tok/s`` and ``prefill TTFT`` -- are
the row's measurement, written by ``_range`` as ``baseline → candidate`` at 2dp
(0dp for TTFT) and ``—`` when either side is missing.  No arm read them, so a row
could keep its correct id and verdict while showing a number the ledger never
held.

The ``max CV`` and ``原因`` cells stay unbound by design: CV needs the writer's
cross-case max, and the reason cell is HTML-escaped and truncated at 150 chars.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import check_evidence as ce  # noqa: E402

DASH = "\u2014"
ARROW = "\u2192"


def _row(run_id, created_at, measured=True):
    metrics = {}
    if measured:
        metrics = {
            "decode_b1": {"baseline": {"primary_tok_s": 15.09},
                          "candidate": {"primary_tok_s": 15.94}},
            "decode_b8": {"baseline": {"primary_tok_s": 80.3},
                          "candidate": {"primary_tok_s": 82.34}},
            "prefill_512": {"baseline": {"ttft_p50_ms": 1157.45},
                            "candidate": {"ttft_p50_ms": 901.63}},
        }
    return {"run_id": run_id, "created_at": created_at, "decision": "rejected",
            "perf_index": 1.0, "metrics": metrics}


def _tr(n, rid, b1=None, b8=None, pf=None):
    b1 = f"15.1 {ARROW} 15.9" if b1 is None else b1
    b8 = f"80.3 {ARROW} 82.3" if b8 is None else b8
    pf = f"1157 {ARROW} 902" if pf is None else pf
    return (
        f'<tr id="cycle-{rid}" class="row rejected" data-decision="rejected">'
        f'<td class="num">{n}</td>'
        f'<td class="mono"><a href="#cycle-{rid}">{rid}</a></td>'
        f'<td class="mono muted">12-02 00:51</td>'
        f'<td><span class="pill">x</span></td>'
        f'<td class="num bad">1.000</td>'
        f'<td class="num">{b1}</td>'
        f'<td class="num">{b8}</td>'
        f'<td class="num">{pf}</td>'
        f'<td class="num ">{DASH}</td>'
        f'<td class="num">{DASH}</td>'
        f'<td class="reason" title=""></td>'
        f"</tr>"
    )


def _page(rows=None):
    rows = rows if rows is not None else [_tr(1, "900000")]
    return ('<table class="cycles"><thead><tr><th>#</th></tr></thead><tbody>'
            + "".join(rows) + "</tbody></table>")


def _tree(tmp_path, page=None, measured=True) -> Path:
    root = tmp_path / "benchmarks"
    (root / "ledger").mkdir(parents=True, exist_ok=True)
    row = _row("900000", "2026-12-02T00:51:00+0800", measured=measured)
    (root / "ledger" / "900000.json").write_text(json.dumps(row))
    dash = root / "results" / "dashboard"
    dash.mkdir(parents=True, exist_ok=True)
    (dash / "index.html").write_text(page if page is not None else _page())
    return root


def _scan(tree: Path):
    rep, counts = [], []
    ce.check_index_table_ranges(rep, [str(tree)], counts)
    return rep, counts


def test_the_measured_cells_are_bound(tmp_path):
    rep, counts = _scan(_tree(tmp_path))

    assert rep == []
    assert counts[1] == 1
    assert counts[2] == counts[3] == 3
    assert counts[4] == 0


def test_a_stale_decode_range_is_reported(tmp_path):
    rep, _ = _scan(_tree(tmp_path, page=_page([_tr(1, "900000", b1=f"15.1 {ARROW} 16.9")])))

    assert len(rep) == 1
    assert rep[0]["check"] == "A30-index-range-drift"
    assert "B1 tok/s" in rep[0]["msg"]


def test_the_ttft_cell_is_formatted_at_zero_decimals(tmp_path):
    rep, counts = _scan(_tree(
        tmp_path, page=_page([_tr(1, "900000", pf=f"1157.45 {ARROW} 901.63")])))

    assert len(rep) == 1
    assert counts[3] == 2
    assert "prefill TTFT" in rep[0]["msg"]


def test_an_unmeasured_row_must_print_a_dash(tmp_path):
    rep, counts = _scan(_tree(tmp_path, measured=False,
                              page=_page([_tr(1, "900000", b1=DASH, b8=DASH, pf=DASH)])))

    assert rep == []
    assert counts[3] == 3


def test_a_number_printed_where_the_ledger_has_no_baseline_is_reported(tmp_path):
    rep, _ = _scan(_tree(tmp_path, measured=False,
                         page=_page([_tr(1, "900000", b1=f"0.0 {ARROW} 15.9",
                                         b8=DASH, pf=DASH)])))

    assert len(rep) == 1
    assert "B1 tok/s" in rep[0]["msg"]


def test_a_page_without_the_table_is_unreadable(tmp_path):
    rep, counts = _scan(_tree(tmp_path, page="<html><body>none</body></html>"))

    assert rep == []
    assert counts[4] == 1
