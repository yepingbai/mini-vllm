"""A221 -- the trend figure must plot the cycles its own ledger holds."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce

G0, G1 = 316.0, 213.8
V0, V1 = 0.0, 0.5
X200, X400, X600 = 233.7, 406.4, 579.0

ROWS = [
    ("2026-12-01T00:00:00+0800", "000001", "accepted", 1.1),
    ("2026-12-01T00:10:00+0800", "000002", "rejected", 0.95),
    ("2026-12-01T00:20:00+0800", "000003", "accepted", 1.05),
]


def _py(value):
    return G0 - (value - V0) / (V1 - V0) * (G0 - G1)


def _px(cycle):
    return X200 + (cycle - 200.0) * (X600 - X200) / 400.0


def _pt(cycle, value):
    return "%.1f,%.1f" % (_px(cycle), _py(value))


def _svg(accepted, refused, grid=True, labels=True, ticks=True):
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="620" height="360">']
    if grid:
        parts.append('<line x1="62" y1="%.1f" x2="604" y2="%.1f" stroke="#e5e7eb"/>' % (G0, G0))
        parts.append('<line x1="62" y1="%.1f" x2="604" y2="%.1f" stroke="#e5e7eb"/>' % (G1, G1))
    if labels:
        parts.append('<text x="54" y="320.0" text-anchor="end">0</text>')
        parts.append('<text x="54" y="217.8" text-anchor="end">0.5</text>')
    if ticks:
        parts.append('<text x="%.1f" y="334" text-anchor="middle">200</text>' % X200)
        parts.append('<text x="%.1f" y="334" text-anchor="middle">400</text>' % X400)
        parts.append('<text x="%.1f" y="334" text-anchor="middle">600</text>' % X600)
    parts.append('<polyline points="%s" fill="none"/>' % " ".join(accepted))
    parts.append('<polyline points="%s" fill="none"/>' % " ".join(refused))
    parts.append("</svg>")
    return "".join(parts)


X500, X1K = 276.6, 491.7


def _px_short(cycle):
    """The axis the shipped figure actually draws: ticks labelled 500 and 1k."""
    return X500 + (cycle - 500.0) * (X1K - X500) / 500.0


def _pt_short(cycle, value):
    return "%.1f,%.1f" % (_px_short(cycle), _py(value))


def _svg_short(accepted, refused, tick_labels=("500", "1k"), frame=False):
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="620" height="360">']
    parts.append('<line x1="62" y1="%.1f" x2="604" y2="%.1f"/>' % (G0, G0))
    parts.append('<line x1="62" y1="%.1f" x2="604" y2="%.1f"/>' % (G1, G1))
    parts.append('<text x="54" y="320.0" text-anchor="end">0</text>')
    parts.append('<text x="54" y="217.8" text-anchor="end">0.5</text>')
    for x, label in ((X500, tick_labels[0]), (X1K, tick_labels[1])):
        parts.append('<text x="%.1f" y="334" text-anchor="middle">%s</text>' % (x, label))
    if frame:
        parts.append('<line x1="62" y1="316" x2="604" y2="316" stroke="#9aa5b1" stroke-width="1"/>')
        parts.append('<line x1="62" y1="34" x2="62" y2="316" stroke="#9aa5b1" stroke-width="1"/>')
    parts.append('<polyline points="%s" fill="none"/>' % " ".join(accepted))
    parts.append('<polyline points="%s" fill="none"/>' % " ".join(refused))
    parts.append("</svg>")
    return "".join(parts)


def _both_short(tmp_path, accepted, refused, **kw):
    _dirs(tmp_path)
    _ledger(tmp_path)
    _figure(tmp_path, _svg_short(accepted, refused, **kw))


def test_shortened_tick_labels_are_read_instead_of_skipped(tmp_path):
    """The shipped figure labels its axis 500 and 1k; a digits-only parser saw no ticks."""
    accepted = [_pt_short(1, 1.1), _pt_short(3, 1.05)]
    refused = [_pt_short(2, 0.95)]
    _both_short(tmp_path, accepted, refused)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 6, 6, 0]


def test_a_point_misplotted_under_shortened_ticks_fires(tmp_path):
    accepted = [_pt_short(250, 1.1), _pt_short(3, 1.05)]
    refused = [_pt_short(2, 0.95)]
    _both_short(tmp_path, accepted, refused)
    rep, counts = _scan(tmp_path)
    assert counts == [1, 6, 5, 1]
    assert rep[0]["check"] == "A221-trend-figure"
    assert "row 000001 cycle is drawn as" in rep[0]["msg"]
    assert "but the ledger holds 1.0" in rep[0]["msg"]


def test_a_tick_label_parser_reads_shortened_numbers():
    assert ce._a221_row("500") == 500
    assert ce._a221_row("1k") == 1000
    assert ce._a221_row("1.5k") == 1500
    assert ce._a221_row("2M") == 2000000
    assert ce._a221_row("1,000") == 1000
    assert ce._a221_row("bogus") is None
    assert ce._a221_row("") is None


def _dirs(tmp_path):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    (tmp_path / "benchmarks" / "results" / "figs").mkdir(parents=True, exist_ok=True)


def _ledger(tmp_path, rows=None):
    for created_at, run_id, decision, perf in (rows if rows is not None else ROWS):
        payload = {"run_id": run_id, "created_at": created_at, "decision": decision,
                   "perf_index": perf}
        (tmp_path / "benchmarks" / "ledger" / ("%s.json" % run_id)).write_text(
            json.dumps(payload), encoding="utf-8")


def _figure(tmp_path, text):
    (tmp_path / "benchmarks" / "results" / "figs" / "perf_trend.svg").write_text(
        text, encoding="utf-8")


def _both(tmp_path, accepted, refused, **kw):
    _dirs(tmp_path)
    _ledger(tmp_path)
    _figure(tmp_path, _svg(accepted, refused, **kw))


def _scan(tmp_path, ledger=True):
    if ledger:
        (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    rep = []
    counts = []
    ce.check_trend_figure_points(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def _clean_points():
    accepted = [_pt(1, 1.1), _pt(3, 1.05)]
    refused = [_pt(2, 0.95)]
    return accepted, refused


def test_a_figure_that_plots_its_ledger_is_clean(tmp_path):
    accepted, refused = _clean_points()
    _both(tmp_path, accepted, refused)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 6, 6, 0]


def test_a_point_drawn_above_its_value_fires(tmp_path):
    accepted, refused = _clean_points()
    accepted = [_pt(1, 1.2), accepted[1]]
    _both(tmp_path, accepted, refused)
    rep, counts = _scan(tmp_path)
    assert counts == [1, 6, 5, 1]
    assert rep[0]["check"] == "A221-trend-figure"
    assert rep[0]["level"] == "WARN"
    assert "row 000001 value is drawn as 1.20" in rep[0]["msg"]


def test_a_point_drawn_on_the_wrong_cycle_fires(tmp_path):
    accepted, refused = _clean_points()
    accepted = [accepted[0], _pt(2, 1.05)]
    _both(tmp_path, accepted, refused)
    rep, counts = _scan(tmp_path)
    assert counts == [1, 6, 5, 1]
    assert "row 000003 cycle is drawn as" in rep[0]["msg"]


def test_a_missing_accepted_point_fires(tmp_path):
    accepted, refused = _clean_points()
    _both(tmp_path, accepted[:1], refused)
    rep, counts = _scan(tmp_path)
    assert counts[3] == 1
    assert "accepted points is drawn as 1 but the ledger holds 2" in rep[0]["msg"]


def test_a_missing_refused_point_fires(tmp_path):
    accepted, refused = _clean_points()
    _both(tmp_path, accepted, refused[:0])
    rep, counts = _scan(tmp_path)
    assert counts[3] == 1
    assert "refused points is drawn as 0 but the ledger holds 1" in rep[0]["msg"]


def test_rows_without_a_perf_index_still_hold_their_cycle_number(tmp_path):
    _dirs(tmp_path)
    rows = [("2026-11-30T23:00:00+0800", "000000", "rejected", None)] + list(ROWS)
    _ledger(tmp_path, rows)
    accepted, refused = _clean_points()
    _figure(tmp_path, _svg([_pt(2, 1.1), _pt(4, 1.05)], [_pt(3, 0.95)]))
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 6, 6, 0]


def test_a_figure_with_one_polyline_is_left_alone(tmp_path):
    _dirs(tmp_path)
    _ledger(tmp_path)
    _figure(tmp_path, '<svg><polyline points="%s"/></svg>' % _pt(1, 1.1))
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_figure_without_axis_labels_is_left_alone(tmp_path):
    accepted, refused = _clean_points()
    _both(tmp_path, accepted, refused, labels=False)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_figure_without_cycle_ticks_is_left_alone(tmp_path):
    accepted, refused = _clean_points()
    _both(tmp_path, accepted, refused, ticks=False)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_missing_figure_is_left_alone(tmp_path):
    _dirs(tmp_path)
    _ledger(tmp_path)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_malformed_points_chunk_is_read_as_no_points(tmp_path):
    _dirs(tmp_path)
    _ledger(tmp_path)
    _figure(tmp_path, _svg(["1.0,2.0,bogus"], []))
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 0, 0, 0]


def test_no_ledger_root_means_no_claim(tmp_path):
    rep, counts = _scan(tmp_path, ledger=False)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_the_warning_names_the_figure_and_the_polyline(tmp_path):
    accepted, refused = _clean_points()
    accepted = [_pt(1, 0.9), accepted[1]]
    _both(tmp_path, accepted, refused)
    rep, _ = _scan(tmp_path)
    assert rep[0]["path"].endswith(os.path.join("figs", "perf_trend.svg"))
    assert rep[0]["line"]
    assert "advisory" in rep[0]["msg"]

FRAME_L, FRAME_R = 62.0, 604.0
TICK_500, TICK_1K = 270.4, 479.1
N_LEDGER = 1299
FRAME_CYCLES = (3, 8, 13)


def _px_frame(cycle, n_rows):
    """The shipped axis: the ruled plot box spans cycle 1..n_rows edge to edge."""
    return FRAME_L + (cycle - 1.0) * (FRAME_R - FRAME_L) / (n_rows - 1.0)


def _pt_frame(cycle, value, n_rows):
    return "%.1f,%.1f" % (_px_frame(cycle, n_rows), _py(value))


def _svg_frame(accepted, refused, swatch=False):
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="620" height="360">']
    parts.append('<line x1="62" y1="%.1f" x2="604" y2="%.1f" stroke="#e5e7eb"/>' % (G0, G0))
    parts.append('<line x1="62" y1="%.1f" x2="604" y2="%.1f" stroke="#e5e7eb"/>' % (G1, G1))
    parts.append('<text x="54" y="320.0" text-anchor="end">0</text>')
    parts.append('<text x="54" y="217.8" text-anchor="end">0.5</text>')
    parts.append('<text x="%.1f" y="334" text-anchor="middle">500</text>' % TICK_500)
    parts.append('<text x="%.1f" y="334" text-anchor="middle">1k</text>' % TICK_1K)
    if swatch:
        parts.append('<line x1="508" y1="40.0" x2="528" y2="40.0" stroke="#9aa5b1" '
                     'stroke-width="2.4"/>')
    parts.append('<line x1="62" y1="316" x2="604" y2="316" stroke="#9aa5b1" stroke-width="1"/>')
    parts.append('<line x1="62" y1="34" x2="62" y2="316" stroke="#9aa5b1" stroke-width="1"/>')
    parts.append('<polyline points="%s" fill="none"/>' % " ".join(accepted))
    parts.append('<polyline points="%s" fill="none"/>' % " ".join(refused))
    parts.append("</svg>")
    return "".join(parts)


def _frame_rows(n_rows=N_LEDGER, accepted=FRAME_CYCLES):
    return [("2026-12-01T00:00:00+0800", "%06d" % index,
             "accepted" if index in accepted else "rejected",
             1.1 if index in accepted else 0.95)
            for index in range(1, n_rows + 1)]


def _frame_points(n_rows=N_LEDGER, accepted=FRAME_CYCLES, knock=0):
    drawn = list(accepted)
    if knock:
        drawn[knock - 1] = accepted[knock - 1] + 1
    acc = [_pt_frame(cycle, 1.1, n_rows) for cycle in drawn]
    ref = [_pt_frame(index, 0.95, n_rows)
           for index in range(1, n_rows + 1) if index not in accepted]
    return acc, ref


def _both_frame(tmp_path, knock=0, **kw):
    _dirs(tmp_path)
    _ledger(tmp_path, _frame_rows())
    accepted, refused = _frame_points(knock=knock)
    _figure(tmp_path, _svg_frame(accepted, refused, **kw))


def test_the_shipped_axis_is_inverted_from_the_plot_frame(tmp_path):
    """The ruled box is exact; the label pair is rounded and then extrapolated."""
    _both_frame(tmp_path)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 8, 8, 0]


def test_a_one_row_misplot_still_fires_under_the_frame_axis(tmp_path):
    _both_frame(tmp_path, knock=1)
    rep, counts = _scan(tmp_path)
    assert counts == [1, 8, 7, 1]
    assert rep[0]["check"] == "A221-trend-figure"
    assert "row 000003 cycle is drawn as" in rep[0]["msg"]
    assert "but the ledger holds 3.0" in rep[0]["msg"]


def test_a_legend_swatch_does_not_displace_the_frame(tmp_path):
    _both_frame(tmp_path, swatch=True)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 8, 8, 0]


def test_a_frame_the_ticks_do_not_confirm_keeps_the_tick_axis(tmp_path):
    accepted = [_pt_short(1, 1.1), _pt_short(3, 1.05)]
    refused = [_pt_short(2, 0.95)]
    _both_short(tmp_path, accepted, refused, frame=True)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 6, 6, 0]


def test_the_frame_span_reader_ignores_everything_but_flat_rules():
    assert ce._a221_frame_span("<svg></svg>") is None
    assert ce._a221_frame_span(
        '<line x1="62" y1="34" x2="62" y2="316" stroke="#9aa5b1"/>') is None
    assert ce._a221_frame_span(
        '<line x1="62" y1="316" x2="604" y2="316" stroke="#e5e7eb"/>') is None
    assert ce._a221_frame_span(
        '<line x1="508" y1="40" x2="528" y2="40" stroke="#9aa5b1"/>'
        '<line x1="62" y1="316" x2="604" y2="316" stroke="#9aa5b1"/>') == (62.0, 604.0)
