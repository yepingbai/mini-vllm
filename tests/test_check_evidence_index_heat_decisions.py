"""A37: the heat table's decision row must be bound to the decisions it colours.

``_heatmap`` draws the last 40 cycles as three ratio rows plus a trailing row of
one dot per cycle, each dot carrying the decision's colour and its label as a
``title``.  A28 binds the axis and A32 every ratio cell, but the dot row was
deliberately left as "a colour and a label, not a number" -- which is still a
claim about the ledger: it is how a reader reads a decision off the heat table.
A row that was re-decided, a decision that lost its palette entry and fell back
to neutral grey, or a window that no longer matches the axis all render as a
decision row still.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import check_evidence as ce  # noqa: E402

COLOURS = {"accepted": "#34d399", "rejected": "#f87171",
           "inconclusive": "#fbbf24", "timeout": "#a78bfa",
           "skipped": "#94a3b8"}
LABELS = ce.A35_LABELS


def _rows(names_decisions):
    rows = []
    for i, (run_id, decision) in enumerate(names_decisions):
        rows.append({"run_id": run_id, "decision": decision,
                     "created_at": f"2026-12-03T20:{i:02d}:00+0800",
                     "perf_index": 1.0})
    return rows


def _page(rows, limit=40, drop_last_dot=False, dot_label=None, dot_colour=None,
          chip_colour=None, extra_dot=False):
    shown = rows[-limit:]
    header = "".join(f'<th title="{r["run_id"]} · 12-03">#{i + 1}</th>'
                     for i, r in enumerate(shown))
    body = ""
    for case in ("B1", "B8", "prefill"):
        body += (f'<tr><th class="rowhead">{case}</th>'
                 + "".join('<td style="background:#111" data-tip="x">1.00</td>'
                           for _ in shown) + "</tr>")
    dots = []
    for i, r in enumerate(shown):
        colour = COLOURS.get(r["decision"], "#94a3b8")
        label = LABELS.get(r["decision"], r["decision"])
        if i == len(shown) - 1:
            colour = dot_colour if dot_colour is not None else colour
            label = dot_label if dot_label is not None else label
        dots.append(f'<span class="mini-dot" style="--c:{colour}" title="{label}"></span>')
        if i == len(shown) - 1 and drop_last_dot:
            dots.pop()
    if extra_dot:
        dots.append('<span class="mini-dot" style="--c:#94a3b8" title="跳过"></span>')
    body += f'<tr><th class="rowhead">决策</th>' + "".join(f"<td>{d}</td>" for d in dots) + "</tr>"
    chips = []
    for r in reversed(rows):
        colour = COLOURS.get(r["decision"], "#94a3b8")
        if chip_colour is not None and r is rows[-1]:
            colour = chip_colour
        chips.append(
            f'<a class="chip {r["decision"]}" href="#cycle-{r["run_id"]}" '
            f'data-tip="#1 {r["run_id"]} · x · perf_index 1.000" '
            f'style="--c:{colour}"><b>{r["run_id"]}</b><span>1.000</span></a>')
    return ('<html><body><div class="chips">' + "".join(chips) + "</div>"
            '<table class="heat"><thead><tr><th></th>' + header + "</tr></thead>"
            "<tbody>" + body + "</tbody></table></body></html>")


def _tree(tmp_path, rows, **kw):
    base = tmp_path / "benchmarks"
    (base / "ledger").mkdir(parents=True)
    for r in rows:
        (base / "ledger" / f'{r["run_id"]}.json').write_text(json.dumps(r))
    dash = base / "results" / "dashboard"
    dash.mkdir(parents=True)
    (dash / "index.html").write_text(_page(rows, **kw), encoding="utf-8")
    gate = base / "results" / "gates" / "999999"
    gate.mkdir(parents=True)
    return base, [str(gate)]


ROWS = _rows([(f"9{i:05d}", "rejected") for i in range(45)])
ROWS[-1] = dict(ROWS[-1], decision="accepted")


def _scan(tmp_path, rows=ROWS, **kw):
    base, paths = _tree(tmp_path, rows, **kw)
    rep, counts = [], []
    ce.check_index_heat_decisions(rep, paths, counts)
    return rep, counts


def test_matching_dots_pass(tmp_path):
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 40, 82, 82, 0]


def test_a_stale_label_is_caught(tmp_path):
    """The dot says the cycle was accepted; the ledger says rejected."""
    rep, _ = _scan(tmp_path, dot_label=LABELS["rejected"])
    assert [r["check"] for r in rep] == ["A37-index-heat-decision-drift"]
    assert "is titled" in rep[0]["msg"]


def test_the_dot_must_agree_with_the_pages_own_chip(tmp_path):
    """Both are the same decision drawn on one page, so both must be one colour."""
    rep, _ = _scan(tmp_path, dot_colour="#94a3b8")
    assert [r["check"] for r in rep] == ["A37-index-heat-decision-drift"]
    assert "while the page's own chip" in rep[0]["msg"]


def test_a_chip_that_disagrees_is_caught_from_the_other_side(tmp_path):
    rep, _ = _scan(tmp_path, chip_colour="#94a3b8")
    assert [r["check"] for r in rep] == ["A37-index-heat-decision-drift"]
    assert "while the page's own chip" in rep[0]["msg"]


def test_the_window_must_cover_the_axis(tmp_path):
    """A dropped dot leaves a column with no decision; the axis still has it."""
    rep, counts = _scan(tmp_path, drop_last_dot=True)
    assert [r["check"] for r in rep] == ["A37-index-heat-decision-drift"]
    assert "for 40 axis column" in rep[0]["msg"]
    assert counts[1] == 39


def test_an_extra_dot_is_caught(tmp_path):
    rep, _ = _scan(tmp_path, extra_dot=True)
    assert [r["check"] for r in rep] == ["A37-index-heat-decision-drift"]
    assert "41 dot(s)" in rep[0]["msg"]


def test_a_page_without_a_decision_row_is_not_a_silent_pass(tmp_path):
    base, paths = _tree(tmp_path, ROWS)
    page = base / "results" / "dashboard" / "index.html"
    page.write_text(page.read_text(encoding="utf-8").replace("决策", "决策X"),
                    encoding="utf-8")
    rep, counts = [], []
    ce.check_index_heat_decisions(rep, paths, counts)
    assert rep == []
    assert counts[4] == 1
