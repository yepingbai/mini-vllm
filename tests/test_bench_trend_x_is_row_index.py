"""Pin the meaning of the x-axis in ``benchmarks/make_trend.py``.

Both figures and the round table below them share one x coordinate, ``xs =
list(range(1, len(entries) + 1))`` (``make_trend.py:109``).  That is a **1-based
row index into ``load()``**, i.e. position in ``created_at`` order -- it is not a
cycle number and it is not ``run_id``.

The shipped captions said otherwise: both charts labelled the axis ``"cycle #"``,
the table's first column was headed ``#``, and the chart title said "by
optimization cycle".  A ``run_id`` is an ``HHMMSS`` wall clock stamp, so cycles
do not increment by one: the ledger has runs minutes apart (``150907``,
``152522``) as neighbours, and a round that skipped its slot leaves a gap of one
row where two ids differ by hours.  A reader who takes the axis at its word
therefore reads two points one row apart as "consecutive cycles" and two points
one *cycle* apart (the scheduled cadence) as a distance that is not drawn at
all.  Nothing failed: the captions are prose, and the plot is generated.

The relabel is caption-only on purpose.  ``xs`` still spans ``1..N`` and the
point order is untouched, so the figures stay byte-identical apart from the one
``<text>`` run carrying the axis title per file -- which is what makes this
landable without a gate run (a zero-effect change cannot be measured against a
3% bar).  ``PERF_TREND.md`` and ``figs/*.svg`` are generated, so the fix and its
proof are both in the generator: ``python benchmarks/make_trend.py`` must
reproduce the committed files exactly.

Landed in cycle 152522.
"""

from __future__ import annotations

import json

import pytest

from benchmarks import make_trend

#: Three rounds whose ``run_id`` order **disagrees** with ``created_at`` order.
#: The ledger is append-only in discovery order, and old rounds are re-filed
#: after newer ones, so this shape is real rather than contrived.
ENTRIES = [
    {
        "run_id": "152522",
        "created_at": "2026-12-16T15:25:22+0800",
        "decision": "accepted",
        "perf_index": 1.05,
        "reason": "",
        "accuracy": {"exact": 12, "total": 12},
        "metrics": {},
    },
    {
        "run_id": "150907",
        "created_at": "2026-12-16T15:09:07+0800",
        "decision": "timeout",
        "perf_index": 1.0,
        "reason": "construction_timeout",
        "accuracy": {"exact": 0, "total": 0},
        "metrics": {},
    },
    {
        "run_id": "093000",
        "created_at": "2026-12-16T09:30:00+0800",
        "decision": "rejected",
        "perf_index": 0.98,
        "reason": "decode_b8_regressed",
        "accuracy": {"exact": 12, "total": 12},
        "metrics": {},
    },
]


def _run_trend(tmp_path, monkeypatch):
    """Render from ``ENTRIES``, capturing every chart's axis labels."""
    ledger = tmp_path / "ledger"
    results = tmp_path / "results"
    results.mkdir(exist_ok=True)
    ledger.mkdir(exist_ok=True)
    for entry in ENTRIES:
        (ledger / f"{entry['run_id']}.json").write_text(json.dumps(entry))

    captured: list[dict] = []

    def fake_line_chart(series, **kwargs):
        captured.append(
            {
                "title": kwargs.get("title", ""),
                "xlabel": kwargs.get("xlabel", ""),
                "points": [list(item["points"]) for item in series],
            }
        )
        return "<svg/>"

    monkeypatch.setattr(make_trend, "LEDGER", ledger)
    monkeypatch.setattr(make_trend, "RESULTS", results)
    monkeypatch.setattr(make_trend, "FIGS", results / "figs")
    monkeypatch.setattr(make_trend, "line_chart", fake_line_chart)
    make_trend.main()
    return captured, (results / "PERF_TREND.md").read_text()


def test_fixture_orders_run_id_against_created_at():
    """Guard: the test must not be able to pass on a ledger that happens to sort."""
    by_created = [e["run_id"] for e in sorted(ENTRIES, key=lambda e: e["created_at"])]
    assert by_created != [e["run_id"] for e in ENTRIES]
    assert len({e["created_at"] for e in ENTRIES}) == len(ENTRIES)


def test_charts_do_not_label_the_axis_as_a_cycle_number(tmp_path, monkeypatch):
    """``xs`` is a row index; an axis titled "cycle #" claims a unit it lacks.

    ``run_id`` is ``HHMMSS``, so one cycle can be 6 minutes or 6 hours after the
    previous row depending on whether rounds were skipped.  The axis cannot show
    that, so it must not promise it.
    """
    captured, _ = _run_trend(tmp_path, monkeypatch)
    assert len(captured) == 2, f"expected the two figures, got {len(captured)}"
    for chart in captured:
        xlabel = chart["xlabel"].lower()
        assert "cycle #" not in xlabel, (
            f"chart {chart['title']!r} labels its x-axis {chart['xlabel']!r}; the drawn "
            f"coordinate is the ledger row index, not a cycle number"
        )
        assert "row" in xlabel, (
            f"chart {chart['title']!r} labels its x-axis {chart['xlabel']!r}; it must name "
            f"the ledger row it actually plots"
        )


def test_perf_index_chart_title_does_not_claim_a_cycle_unit(tmp_path, monkeypatch):
    """The title travels with the figure into slides; it must not overclaim either."""
    captured, _ = _run_trend(tmp_path, monkeypatch)
    trend = next(c for c in captured if "perf_index" in c["title"].lower())
    assert "optimization cycle" not in trend["title"].lower(), trend["title"]
    assert "ledger row" in trend["title"].lower(), trend["title"]


def test_table_header_is_selected_structurally_not_by_its_caption(tmp_path, monkeypatch):
    """The header is a *machine key* again, but the key is structure, not prose.

    ``check_evidence`` used to bind A23 on ``line.startswith("| # | run_id |")``,
    which made the text of the first header cell load-bearing: relabelling the
    ``#`` column turned a correct report into 0 bound rows and red the audit with
    ``A23-trend-report-unreadable``.  The predicate is now
    ``_is_trend_table_header`` -- a numbered row's first cell is digits, a
    header's is not, and the row names ``run_id`` and ``perf_index`` -- so a
    caption change is free while a *data* row still cannot be mistaken for the
    header.  The row-index meaning stays carried by the ``读图规则`` bullet.
    """
    from scripts import check_evidence as C

    _captured, text = _run_trend(tmp_path, monkeypatch)
    header = next(
        line for line in text.splitlines() if line.startswith("|") and "run_id" in line
    )
    assert C._is_trend_table_header(header), header
    assert C._is_markdown_header_row(header), header

    renamed = header.replace("| # |", "| 序号 |", 1)
    assert renamed != header
    assert C._is_trend_table_header(renamed), (
        f"renaming the first header cell to {renamed!r} must not unbind A23"
    )

    data_row = next(line for line in text.splitlines() if line.startswith("| 1 |"))
    assert not C._is_trend_table_header(data_row), data_row
    assert not C._is_markdown_header_row(data_row), data_row

    rows = [line for line in text.splitlines() if line.startswith("| ") and "`" in line]
    assert len(rows) == len(ENTRIES)
    # ``load()`` sorts by ``created_at``, so the index runs 1..N in that order and
    # *not* in ``run_id`` order -- which is the substitution this test rules out.
    by_created = sorted(ENTRIES, key=lambda e: e["created_at"])
    assert [e["run_id"] for e in by_created] != [e["run_id"] for e in ENTRIES]
    for expected_index, (row, entry) in enumerate(zip(rows, by_created), start=1):
        cells = [cell.strip() for cell in row.split("|")]
        assert cells[1] == str(expected_index), row
        assert cells[2] == f"`{entry['run_id']}`", row


def test_read_the_chart_section_explains_the_x_axis(tmp_path, monkeypatch):
    """A relabelled axis still needs one sentence saying what the number is.

    Without it the reader has no way to know that two adjacent points may be
    hours apart, which is the whole misreading the relabel exists to prevent.
    """
    _captured, text = _run_trend(tmp_path, monkeypatch)
    rules = text.split("## 读图规则", 1)
    assert len(rules) == 2, "PERF_TREND.md lost its 读图规则 section"
    assert "ledger row #" in rules[1], "读图规则 never explains the ledger-row x-axis"
    assert "cycle 编号" in rules[1] or "cycle 号" in rules[1], (
        "读图规则 must say the x-axis is not a cycle number"
    )


def test_regeneration_is_byte_stable_and_keeps_the_row_order(tmp_path, monkeypatch):
    """The relabel must not move a single point: only the caption text changed."""
    captured, first = _run_trend(tmp_path, monkeypatch)
    second_captured, second = _run_trend(tmp_path, monkeypatch)
    assert first == second
    assert captured == second_captured

    trend = next(c for c in captured if "perf_index" in c["title"].lower())
    for series in trend["points"]:
        for x, _y in series:
            assert isinstance(x, int) and 1 <= x <= len(ENTRIES)


@pytest.mark.parametrize("label", ["ledger row #"])
def test_axis_label_matches_the_documented_wording(label):
    """One wording for both figures, so the two charts cannot drift apart."""
    source = open(make_trend.__file__, encoding="utf-8").read()
    assert source.count(f'xlabel="{label}"') == 2
    assert 'xlabel="cycle #"' not in source
