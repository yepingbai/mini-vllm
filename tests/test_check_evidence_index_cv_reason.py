"""A31: the cycle table's last two claims must be re-derivable too.

A29 bound the row's identity and verdict, A30 its three measured cells.  Two cells
stayed unbound and are closed here:

* ``max CV`` is the writer's *cross-case* maximum -- per case the larger of the
  baseline and candidate CV, then the max over the cases -- so it cannot be read
  off any single metric block.
* ``原因`` renders the row's own ``reason`` twice: HTML-escaped in the ``title``
  attribute (full text) and as its first 150 characters plus ``…`` in the body.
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


def _row(run_id, created_at, reason="", cvs=(0.011, 0.023, 0.045, 0.019, 0.031, 0.012)):
    metrics = {
        "decode_b1": {"baseline": {"primary_tok_s": 15.09, "primary_tok_s_cv": cvs[0]},
                      "candidate": {"primary_tok_s": 15.94, "primary_tok_s_cv": cvs[1]}},
        "decode_b8": {"baseline": {"primary_tok_s": 80.3, "primary_tok_s_cv": cvs[2]},
                      "candidate": {"primary_tok_s": 82.34, "primary_tok_s_cv": cvs[3]}},
        "prefill_512": {"baseline": {"ttft_p50_ms": 1157.45, "ttft_cv": cvs[4]},
                        "candidate": {"ttft_p50_ms": 901.63, "ttft_cv": cvs[5]}},
    }
    return {"run_id": run_id, "created_at": created_at, "decision": "rejected",
            "perf_index": 1.0, "metrics": metrics, "reason": reason}


def _tr(n, rid, cv="4.5%", reason=""):
    short = reason[:150] + ("\u2026" if len(reason) > 150 else "")
    return (
        f'<tr id="cycle-{rid}" class="row rejected" data-decision="rejected">'
        f'<td class="num">{n}</td>'
        f'<td class="mono"><a href="#cycle-{rid}">{rid}</a></td>'
        f'<td class="mono muted">12-02 00:51</td>'
        f'<td><span class="pill">x</span></td>'
        f'<td class="num bad">1.000</td>'
        f'<td class="num">15.1 {ARROW} 15.9</td>'
        f'<td class="num">80.3 {ARROW} 82.3</td>'
        f'<td class="num">1157 {ARROW} 902</td>'
        f'<td class="num ">{cv}</td>'
        f'<td class="num">{DASH}</td>'
        f'<td class="reason" title="{reason}">{short}</td>'
        f"</tr>"
    )


def _page(rows=None):
    rows = rows if rows is not None else [_tr(1, "900000")]
    return ('<table class="cycles"><thead><tr><th>#</th></tr></thead><tbody>'
            + "".join(rows) + "</tbody></table>")


def _tree(tmp_path, page=None, row=None) -> Path:
    root = tmp_path / "benchmarks"
    (root / "ledger").mkdir(parents=True, exist_ok=True)
    row = row if row is not None else _row("900000", "2026-12-02T00:51:00+0800")
    (root / "ledger" / f"{row['run_id']}.json").write_text(json.dumps(row))
    dash = root / "results" / "dashboard"
    dash.mkdir(parents=True, exist_ok=True)
    (dash / "index.html").write_text(page if page is not None else _page())
    return root


def _scan(tree: Path):
    rep, counts = [], []
    ce.check_index_table_cv_reason(rep, [str(tree)], counts)
    return rep, counts


def test_the_cv_maximum_and_reason_are_bound(tmp_path):
    rep, counts = _scan(_tree(tmp_path))

    assert rep == []
    assert counts[1] == 1
    assert counts[2] == counts[3] == 3
    assert counts[4] == 0


def test_the_cv_cell_is_the_cross_case_maximum_not_one_block(tmp_path):
    # The largest CV is the decode_b8 baseline (4.5%); a board reading only the
    # candidate side would print 1.9%.
    rep, counts = _scan(_tree(tmp_path, page=_page([_tr(1, "900000", cv="4.5%")])))

    assert rep == []
    assert counts[3] == 3


def test_a_stale_cv_cell_is_reported(tmp_path):
    rep, _ = _scan(_tree(tmp_path, page=_page([_tr(1, "900000", cv="1.9%")])))

    assert len(rep) == 1
    assert rep[0]["check"] == "A31-index-cv-reason-drift"
    assert "max CV" in rep[0]["msg"]


def test_a_long_reason_is_truncated_in_the_body_and_full_in_the_title(tmp_path):
    reason = "x" * 200
    rep, counts = _scan(_tree(tmp_path, row=_row("900000", "2026-12-02T00:51:00+0800", reason),
                              page=_page([_tr(1, "900000", reason=reason)])))

    assert rep == []
    assert counts[3] == 3


def test_a_stale_truncated_reason_is_reported(tmp_path):
    reason = "y" * 200
    rep, _ = _scan(_tree(tmp_path, row=_row("900000", "2026-12-02T00:51:00+0800", reason),
                         page=_page([_tr(1, "900000", reason=reason[:100])])))

    assert len(rep) == 1
    assert "reason" in rep[0]["msg"]


def test_a_page_without_the_table_is_unreadable(tmp_path):
    rep, counts = _scan(_tree(tmp_path, page="<html><body>none</body></html>"))

    assert rep == []
    assert counts[4] == 1
