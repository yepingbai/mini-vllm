"""A222 -- the throughput figure must plot the numbers its own ledger holds."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce

G0, G1 = 316.0, 238.8
V0, V1 = 0.0, 25.0

ROWS = [
    ("2026-12-01T00:00:00+0800", "000001",
     {"decode_b1": {"baseline": {"decode_tok_s": 9.0}, "candidate": {"decode_tok_s": 10.0}},
      "decode_b8": {"baseline": {"decode_tok_s": 48.0}, "candidate": {"decode_tok_s": 50.0}}}),
    ("2026-12-01T00:10:00+0800", "000002", {}),
    ("2026-12-01T00:20:00+0800", "000003",
     {"decode_b1": {"baseline": {"decode_tok_s": 9.5}, "candidate": {"decode_tok_s": 11.0}},
      "decode_b8": {"baseline": {"decode_tok_s": 49.0}, "candidate": {"decode_tok_s": 52.0}}}),
]

LEGEND = ("B1 candidate", "B1 baseline", "B8 candidate", "B8 baseline")


def _py(value):
    return G0 - (value - V0) / (V1 - V0) * (G0 - G1)


def _pt(value, x=100.0):
    return "%.1f,%.1f" % (x, _py(value))


def _svg(series, legend=LEGEND, labels=True, grid=True):
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="620" height="360">']
    if grid:
        parts.append('<line x1="62" y1="%.1f" x2="604" y2="%.1f" stroke="#e5e7eb"/>' % (G0, G0))
        parts.append('<line x1="62" y1="%.1f" x2="604" y2="%.1f" stroke="#e5e7eb"/>' % (G1, G1))
    if labels:
        parts.append('<text x="54" y="320.0" text-anchor="end">0</text>')
        parts.append('<text x="54" y="242.8" text-anchor="end">25</text>')
    for name in legend:
        parts.append('<text x="%d" y="20">%s</text>' % (100 + 40 * legend.index(name), name))
    for points in series:
        parts.append('<polyline points="%s" fill="none"/>' % " ".join(points))
    parts.append("</svg>")
    return "".join(parts)


def _clean_series():
    return [
        [_pt(10.0, 100.0), _pt(11.0, 200.0)],
        [_pt(9.0, 100.0), _pt(9.5, 200.0)],
        [_pt(50.0, 100.0), _pt(52.0, 200.0)],
        [_pt(48.0, 100.0), _pt(49.0, 200.0)],
    ]


def _dirs(tmp_path):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    (tmp_path / "benchmarks" / "results" / "figs").mkdir(parents=True, exist_ok=True)


def _ledger(tmp_path, rows=None):
    for created_at, run_id, metrics in (rows if rows is not None else ROWS):
        payload = {"run_id": run_id, "created_at": created_at, "metrics": metrics,
                   "decision": "rejected", "perf_index": 1.0}
        (tmp_path / "benchmarks" / "ledger" / ("%s.json" % run_id)).write_text(
            json.dumps(payload), encoding="utf-8")


def _both(tmp_path, series=None, **kw):
    _dirs(tmp_path)
    _ledger(tmp_path)
    (tmp_path / "benchmarks" / "results" / "figs" / "perf_abs.svg").write_text(
        _svg(series if series is not None else _clean_series(), **kw), encoding="utf-8")


def _scan(tmp_path, ledger=True):
    if ledger:
        (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    rep = []
    counts = []
    ce.check_abs_figure_points(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_figure_that_plots_its_ledger_is_clean(tmp_path):
    _both(tmp_path)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 12, 12, 0]


def test_a_point_drawn_above_its_throughput_fires(tmp_path):
    series = _clean_series()
    series[2] = [_pt(50.0, 100.0), _pt(55.0, 200.0)]
    _both(tmp_path, series)
    rep, counts = _scan(tmp_path)
    assert counts == [1, 12, 11, 1]
    assert rep[0]["check"] == "A222-abs-figure"
    assert rep[0]["level"] == "WARN"
    assert "B8 candidate row 000003 is drawn as" in rep[0]["msg"]


def test_a_series_that_lost_a_point_fires(tmp_path):
    series = _clean_series()
    series[3] = series[3][:1]
    _both(tmp_path, series)
    rep, counts = _scan(tmp_path)
    assert "B8 baseline points is drawn as 1 but the ledger holds 2" in rep[0]["msg"]


def test_rows_without_metrics_are_not_plotted(tmp_path):
    _both(tmp_path)
    rep, counts = _scan(tmp_path)
    assert counts == [1, 12, 12, 0]


def test_a_missing_decode_window_falls_back_to_the_whole_clock_number(tmp_path):
    rows = [("2026-12-01T00:00:00+0800", "000001",
             {"decode_b8": {"baseline": {"out_tok_s": 48.0},
                            "candidate": {"out_tok_s": 50.0}}})]
    _dirs(tmp_path)
    _ledger(tmp_path, rows)
    (tmp_path / "benchmarks" / "results" / "figs" / "perf_abs.svg").write_text(
        _svg([[], [], [_pt(50.0, 100.0)], [_pt(48.0, 100.0)]]), encoding="utf-8")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 6, 6, 0]


def test_a_figure_without_a_legend_is_left_alone(tmp_path):
    _both(tmp_path, legend=())
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_legend_out_of_the_writers_order_is_left_alone(tmp_path):
    _both(tmp_path, legend=("B8 baseline", "B1 candidate", "B1 baseline", "B8 candidate"))
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_figure_with_one_polyline_is_left_alone(tmp_path):
    _both(tmp_path, series=[_clean_series()[0]])
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_figure_without_value_labels_is_left_alone(tmp_path):
    _both(tmp_path, labels=False)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_missing_figure_is_left_alone(tmp_path):
    _dirs(tmp_path)
    _ledger(tmp_path)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_malformed_series_is_read_as_no_points(tmp_path):
    series = _clean_series()
    series[1] = ["1.0,2.0,bogus"]
    _both(tmp_path, series)
    rep, counts = _scan(tmp_path)
    assert counts[3] == 1
    assert "B1 baseline points is drawn as 0" in rep[0]["msg"]


def test_no_ledger_root_means_no_claim(tmp_path):
    rep, counts = _scan(tmp_path, ledger=False)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_the_warning_names_the_figure_and_the_polyline(tmp_path):
    series = _clean_series()
    series[0] = [_pt(1.0, 100.0), _pt(11.0, 200.0)]
    _both(tmp_path, series)
    rep, _ = _scan(tmp_path)
    assert rep[0]["path"].endswith(os.path.join("figs", "perf_abs.svg"))
    assert rep[0]["line"]
    assert "advisory" in rep[0]["msg"]
