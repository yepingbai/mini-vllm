"""The committed trend figure must plot the archive's own rows.

Measured on the intact archive: the figure holds 11 accepted points and 1317
other points, exactly the 11 accepted rows and the 1317 non-accepted rows that
recorded a perf_index; every point decodes to its row's metric within the
half-pixel the drawing rounds to, and the second series begins where the x
coordinate falls back.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402

TICKS = ((0.0, 316.0), (0.5, 213.8), (1.0, 111.6))
SCALE = 204.4


def _svg(points):
    body = []
    for _, grid in TICKS:
        body.append(f'<line x1="62" y1="{grid:.1f}" x2="604" y2="{grid:.1f}" stroke="#e5e7eb"/>')
    for value, grid in TICKS:
        body.append(f'<text x="54" y="{grid + 4:.1f}" text-anchor="end">{value:g}</text>')
    for x, value in points:
        body.append(f'<circle cx="{x:.1f}" cy="{316.0 - value * SCALE:.1f}"/>')
    return '<svg xmlns="http://www.w3.org/2000/svg">' + "".join(body) + "</svg>"


def _figure(root, points):
    path = Path(root) / "benchmarks" / "results" / "figs" / "perf_trend.svg"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_svg(points))


def _rows(root, rows):
    ledger = Path(root) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    for row in rows:
        (ledger / f"{row['run_id']}.json").write_text(json.dumps(row))


ROWS = (
    {"run_id": "010008", "created_at": "2026-11-30T01:00:00+0800",
     "decision": "accepted", "perf_index": 1.125},
    {"run_id": "011820", "created_at": "2026-11-30T01:20:00+0800",
     "decision": "rejected", "perf_index": 0.98},
    {"run_id": "015004", "created_at": "2026-11-30T02:00:00+0800",
     "decision": "accepted", "perf_index": 1.0625},
    {"run_id": "020000", "created_at": "2026-11-30T02:30:00+0800",
     "decision": "rejected", "perf_index": None},
)
POINTS = ((62.0, 1.125), (100.0, 1.0625), (62.4, 0.98))


def _tree(root, points=POINTS, rows=ROWS):
    _rows(root, rows)
    _figure(root, points)


def test_the_real_figure_plots_the_archive():
    assert crs._perf_trend_figure_unbound(ROOT) == []


def test_an_agreeing_figure_passes(tmp_path):
    _tree(tmp_path)
    assert crs._perf_trend_figure_unbound(tmp_path) == []


def test_a_missing_figure_is_silent(tmp_path):
    _rows(tmp_path, ROWS)
    assert crs._perf_trend_figure_unbound(tmp_path) == []


def test_an_empty_figure_is_silent(tmp_path):
    _tree(tmp_path, points=())
    assert crs._perf_trend_figure_unbound(tmp_path) == []


def test_an_accepted_point_that_plots_another_value_is_a_contradiction(tmp_path):
    _tree(tmp_path, points=((62.0, 1.2), (100.0, 1.0625), (62.4, 0.98)))
    bad = crs._perf_trend_figure_unbound(tmp_path)
    assert len(bad) == 1 and "accepted point 0" in bad[0]


def test_an_other_point_that_plots_another_value_is_a_contradiction(tmp_path):
    _tree(tmp_path, points=((62.0, 1.125), (100.0, 1.0625), (62.4, 0.5)))
    bad = crs._perf_trend_figure_unbound(tmp_path)
    assert len(bad) == 1 and "other point 2" in bad[0]


def test_an_extra_accepted_point_is_a_contradiction(tmp_path):
    _tree(tmp_path, points=((62.0, 1.125), (100.0, 1.0625), (120.0, 1.0),
                            (62.4, 0.98)))
    bad = crs._perf_trend_figure_unbound(tmp_path)
    assert len(bad) == 1 and "3 accepted points over 2 rows" in bad[0]


def test_a_missing_other_point_is_a_contradiction(tmp_path):
    _tree(tmp_path, points=((62.0, 1.125), (100.0, 1.0625)))
    bad = crs._perf_trend_figure_unbound(tmp_path)
    assert len(bad) == 1 and "0 other points over 1 rows" in bad[0]


def test_a_row_without_a_metric_is_not_drawn(tmp_path):
    rows = [dict(row) for row in ROWS]
    _tree(tmp_path, rows=rows)
    assert crs._perf_trend_figure_unbound(tmp_path) == []


def test_a_boolean_metric_is_not_a_number(tmp_path):
    rows = [dict(ROWS[0]), dict(ROWS[1]), dict(ROWS[2]),
            {"run_id": "020000", "created_at": "2026-11-30T02:30:00+0800",
             "decision": "rejected", "perf_index": True}]
    _tree(tmp_path, rows=rows)
    assert crs._perf_trend_figure_unbound(tmp_path) == []


def test_the_drawing_rounds_to_a_half_pixel(tmp_path):
    _tree(tmp_path, points=((62.0, 1.1253), (100.0, 1.0625), (62.4, 0.98)))
    assert crs._perf_trend_figure_unbound(tmp_path) == []


def test_a_figure_without_ticks_is_silent(tmp_path):
    _rows(tmp_path, ROWS)
    path = Path(tmp_path) / "benchmarks" / "results" / "figs" / "perf_trend.svg"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('<svg><circle cx="62.0" cy="91.8"/></svg>')
    assert crs._perf_trend_figure_unbound(tmp_path) == []


def test_an_archive_without_ledger_rows_draws_nothing(tmp_path):
    _figure(tmp_path, ())
    assert crs._perf_trend_figure_unbound(tmp_path) == []


def test_rows_are_read_in_created_at_order_not_directory_order(tmp_path):
    rows = (dict(ROWS[2]), dict(ROWS[0]), dict(ROWS[1]), dict(ROWS[3]))
    _tree(tmp_path, rows=rows)
    assert crs._perf_trend_figure_unbound(tmp_path) == []
