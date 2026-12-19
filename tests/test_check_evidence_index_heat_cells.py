"""A32: the heat table's coloured body must restate the ledger's triples.

A28 bound the axis above the heat table -- ordinals, run_ids, stamps.  The body
underneath is the board's comparison: one row per case, one coloured cell per
cycle, each carrying the ratio at 2dp plus a ``data-tip`` restating the metric
pair (``#n <run_id> \u00b7 <case> \u00b7 <base> \u2192 <candidate>``).
``make_dashboard`` renders that tip from the raw record, including ``None`` for a
cycle that measured nothing, so the tip is a claim about the row.  A rewritten
ratio -- or a tip left over from a different row -- keeps its colour and still
reads as the comparison.

A32 re-derives both values for every cell of the three case rows and skips the
trailing decision-dot row, whose claim is a colour and a label, not a number.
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
LABELS = {"decode_b1": "B1 decode", "decode_b8": "B8 decode",
          "prefill_512": "prefill 512 TTFT"}


def _row(run_id, n, b1=(100.0, 110.0), b8=(800.0, 880.0), pre=(10.0, 12.5),
         created="2026-12-01T00:50:00+0800"):
    """One ledger row; each case carries the metric pair the tip restates."""
    b1_base, b1_cand = b1
    b8_base, b8_cand = b8
    pre_base, pre_cand = pre
    return {
        "run_id": run_id, "created_at": created, "decision": "rejected",
        "metrics": {
            "decode_b1": {
                "ratio_tok_s": b1_cand / b1_base if b1_base else None,
                "baseline": {"primary_tok_s": b1_base},
                "candidate": {"primary_tok_s": b1_cand},
            },
            "decode_b8": {
                "ratio_tok_s": b8_cand / b8_base if b8_base else None,
                "baseline": {"primary_tok_s": b8_base},
                "candidate": {"primary_tok_s": b8_cand},
            },
            "prefill_512": {
                "ratio_ttft_base_over_candidate": pre_base / pre_cand if pre_cand else None,
                "baseline": {"ttft_p50_ms": pre_base},
                "candidate": {"ttft_p50_ms": pre_cand},
            },
        },
    }


def _cells(rows, run_ids=None):
    """The three case rows, built the way ``make_dashboard._heatmap`` builds them."""
    run_ids = run_ids if run_ids is not None else [r["run_id"] for r in rows]
    out = []
    for case in ("decode_b1", "decode_b8", "prefill_512"):
        cells = []
        for i, row in enumerate(rows):
            block = row["metrics"][case]
            if case == "prefill_512":
                ratio = block["ratio_ttft_base_over_candidate"]
                base = block["baseline"]["ttft_p50_ms"]
                cand = block["candidate"]["ttft_p50_ms"]
            else:
                ratio = block["ratio_tok_s"]
                base = block["baseline"]["primary_tok_s"]
                cand = block["candidate"]["primary_tok_s"]
            text = DASH if ratio is None else f"{ratio:.2f}"
            tip = f'#{i + 1} {run_ids[i]} \u00b7 {LABELS[case]} \u00b7 {base} {ARROW} {cand}'
            cells.append(f'<td style="background:#fff" data-tip="{tip}">{text}</td>')
        out.append(f'<tr><th class="rowhead">{LABELS[case]}</th>{"".join(cells)}</tr>')
    dots = "".join('<td><span class="mini-dot" title="rejected"></span></td>' for _ in rows)
    out.append(f'<tr><th class="rowhead">\u51b3\u7b56</th>{dots}</tr>')
    return out


def _page(rows, body=None):
    body = body if body is not None else _cells(rows)
    head = "".join(f'<th title="{r["run_id"]} \u00b7 x">#{i + 1}</th>'
                   for i, r in enumerate(rows))
    return ('<section class="kpis"></section>'
            f'<table class="heat"><thead><tr><th></th>{head}</tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table>')


def _tree(tmp_path, page=None, rows=None) -> Path:
    rows = rows if rows is not None else [_row("900000", 1), _row("900001", 2)]
    root = tmp_path / "benchmarks"
    (root / "ledger").mkdir(parents=True, exist_ok=True)
    for row in rows:
        (root / "ledger" / f"{row['run_id']}.json").write_text(json.dumps(row))
    dash = root / "results" / "dashboard"
    dash.mkdir(parents=True, exist_ok=True)
    (dash / "index.html").write_text(page if page is not None else _page(rows))
    return root


def _scan(tree: Path):
    rep, counts = [], []
    ce.check_index_heat_cells(rep, [str(tree)], counts)
    return rep, counts


def test_matching_heat_body_passes(tmp_path):
    rep, counts = _scan(_tree(tmp_path))
    assert rep == []
    assert counts == [1, 6, 12, 12, 0]


def test_rewritten_ratio_is_reported(tmp_path):
    rows = [_row("900000", 1), _row("900001", 2)]
    body = _cells(rows)
    body[0] = body[0].replace(">1.10<", ">1.15<", 1)
    tree = _tree(tmp_path, _page(rows, body), rows)
    rep, _ = _scan(tree)
    assert [r["check"] for r in rep] == [
        "A32-index-heat-cell-drift"]
    assert "1.15" in rep[0]["msg"]


def test_stale_tip_is_reported(tmp_path):
    rows = [_row("900000", 1), _row("900001", 2)]
    body = _cells(rows)
    body[1] = body[1].replace("#2", "#1", 1)
    tree = _tree(tmp_path, _page(rows, body), rows)
    rep, _ = _scan(tree)
    assert [r["check"] for r in rep] == [
        "A32-index-heat-cell-drift"]
    assert "tip" in rep[0]["msg"]


def test_unmeasured_cycle_is_dash_and_none_pair(tmp_path):
    """A cycle with no metrics renders an em dash and a ``None`` pair; both bind."""
    rows = [_row("900000", 1), _row("900001", 2)]
    rows[1]["metrics"]["decode_b8"].update(
        {"ratio_tok_s": None,
         "baseline": {"primary_tok_s": None}, "candidate": {"primary_tok_s": None}})
    tree = _tree(tmp_path, _page(rows), rows)
    rep, counts = _scan(tree)
    assert rep == []
    assert counts == [1, 6, 12, 12, 0]


def test_missing_heat_table_is_unreadable(tmp_path):
    tree = _tree(tmp_path, '<section class="kpis"></section>')
    rep, counts = _scan(tree)
    assert counts[4] == 1
    assert counts[3] == 0
    assert rep == []


def test_decision_row_is_not_bound(tmp_path):
    """The dot row carries no numbers, so a hand-edited dot stays out of scope."""
    rows = [_row("900000", 1), _row("900001", 2)]
    body = _cells(rows)
    body[-1] = body[-1].replace('title="rejected"', 'title="accepted"')
    tree = _tree(tmp_path, _page(rows, body), rows)
    rep, counts = _scan(tree)
    assert rep == []
    assert counts[1] == 6
