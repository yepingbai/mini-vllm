"""The absolute-throughput figure must decode to the rows it draws.

Measured on the intact archive: four series of 93 points each sit over exactly
the 93 ledger rows that record that case's throughput on both sides, and every
point decodes to its row's value within 0.033 tok/s and to its row's column
within 0.05 px.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402

LEFT, RIGHT, BASE = 62.0, 604.0, 316.0
SCALE = 2.88  # pixels per tok/s
TICKS = ((0.0, BASE), (25.0, BASE - 25 * SCALE), (50.0, BASE - 50 * SCALE))
COLOURS = {"#2f6fb3": ("decode_b1", "candidate"),
           "#9aa5b1": ("decode_b1", "baseline"),
           "#2a9d8f": ("decode_b8", "candidate"),
           "#c9b8a8": ("decode_b8", "baseline")}


def _row(run_id, created_at, **metrics):
    return {"run_id": run_id, "created_at": created_at, "metrics": metrics}


def _both(b1=(20.0, 18.0), b8=(80.0, 78.0)):
    metrics = {}
    if b1 is not None:
        metrics["decode_b1"] = {"candidate": {"decode_tok_s": b1[0]},
                                "baseline": {"decode_tok_s": b1[1]}}
    if b8 is not None:
        metrics["decode_b8"] = {"candidate": {"decode_tok_s": b8[0]},
                                "baseline": {"decode_tok_s": b8[1]}}
    return metrics


ROWS = (
    _row("010008", "2026-11-30T01:00:00+0800", **_both()),
    _row("011820", "2026-11-30T01:20:00+0800", **_both((21.0, 19.0), (81.0, 79.0))),
    _row("015004", "2026-11-30T02:00:00+0800", **_both((22.0, 17.5), None)),
)


def _points(values, indices=None, lo=1, hi=3):
    if indices is None:
        indices = list(range(lo, lo + len(values)))
    return [(LEFT + (index - lo) / (hi - lo) * (RIGHT - LEFT), value)
            for index, value in zip(indices, values)]


DRAWN = {
    "#2f6fb3": _points([20.0, 21.0, 22.0]),
    "#9aa5b1": _points([18.0, 19.0, 17.5]),
    "#2a9d8f": _points([80.0, 81.0]),
    "#c9b8a8": _points([78.0, 79.0]),
}


def _svg(drawn, colour_of=COLOURS, ticks=TICKS, axis=True):
    body = []
    for value, grid in ticks:
        body.append(f'<line x1="{LEFT}" y1="{grid:.1f}" x2="{RIGHT}" '
                    f'y2="{grid:.1f}" stroke="#e5e7eb"/>')
        body.append(f'<text x="54" y="{grid + 4:.1f}" text-anchor="end" '
                    f'fill="#52606d">{value:g}</text>')
    if axis:
        body.append(f'<line x1="{LEFT}" y1="{BASE:.1f}" x2="{RIGHT}" y2="{BASE:.1f}" '
                    f'stroke="#9aa5b1"/>')
    for fill, points in drawn.items():
        for cx, value in points:
            body.append(f'<circle cx="{cx:.1f}" cy="{BASE - value * SCALE:.1f}" r="3" '
                        f'fill="{fill}"/>')
    return ('<svg xmlns="http://www.w3.org/2000/svg">'
            '<text x="310" y="20">Absolute decode throughput (B=1 / B=8)</text>'
            + "".join(body) + "</svg>")


def _tree(root, drawn=None, rows=ROWS, **kwargs):
    ledger = Path(root) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    for row in rows:
        (ledger / f"{row['run_id']}.json").write_text(json.dumps(row))
    fig = Path(root) / "benchmarks" / "results" / "figs" / "perf_abs.svg"
    fig.parent.mkdir(parents=True, exist_ok=True)
    fig.write_text(_svg(DRAWN if drawn is None else drawn, **kwargs))


def test_the_real_figure_decodes_to_the_archive():
    assert crs._perf_abs_figure_points_unbound(ROOT) == []


def test_an_agreeing_figure_passes(tmp_path):
    _tree(tmp_path)
    assert crs._perf_abs_figure_points_unbound(tmp_path) == []


def test_a_missing_figure_is_silent(tmp_path):
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    for row in ROWS:
        (ledger / f"{row['run_id']}.json").write_text(json.dumps(row))
    assert crs._perf_abs_figure_points_unbound(tmp_path) == []


def test_a_figure_without_ticks_is_silent(tmp_path):
    _tree(tmp_path, ticks=())
    assert crs._perf_abs_figure_points_unbound(tmp_path) == []


def test_a_figure_without_an_axis_is_silent(tmp_path):
    _tree(tmp_path, axis=False)
    assert crs._perf_abs_figure_points_unbound(tmp_path) == []


def test_a_point_that_plots_another_value_is_a_contradiction(tmp_path):
    drawn = dict(DRAWN)
    drawn["#2a9d8f"] = [(DRAWN["#2a9d8f"][0][0], 80.0), (DRAWN["#2a9d8f"][1][0], 83.0)]
    _tree(tmp_path, drawn)
    bad = crs._perf_abs_figure_points_unbound(tmp_path)
    assert bad and "plots" in bad[0] and "decode_b8/candidate" in bad[0]


def test_a_point_in_the_wrong_column_is_a_contradiction(tmp_path):
    drawn = dict(DRAWN)
    drawn["#9aa5b1"] = [(DRAWN["#9aa5b1"][0][0], 18.0),
                        (DRAWN["#9aa5b1"][1][0] + 3.0, 19.0),
                        (DRAWN["#9aa5b1"][2][0], 17.5)]
    _tree(tmp_path, drawn)
    bad = crs._perf_abs_figure_points_unbound(tmp_path)
    assert bad and "column" in bad[0]


def test_an_extra_point_is_a_contradiction(tmp_path):
    drawn = dict(DRAWN)
    drawn["#c9b8a8"] = DRAWN["#c9b8a8"] + [(333.0, 78.5)]
    _tree(tmp_path, drawn)
    bad = crs._perf_abs_figure_points_unbound(tmp_path)
    assert bad and "over 2 rows" in bad[0]


def test_a_missing_series_is_a_contradiction(tmp_path):
    drawn = {key: value for key, value in DRAWN.items() if key != "#2a9d8f"}
    _tree(tmp_path, drawn)
    bad = crs._perf_abs_figure_points_unbound(tmp_path)
    assert bad and "draws 0 decode_b8/candidate points" in bad[0]


def test_a_row_without_a_case_is_not_drawn(tmp_path):
    rows = ROWS + (_row("020000", "2026-11-30T02:30:00+0800",
                        decode_b1=ROWS[0]["metrics"]["decode_b1"]),)
    _tree(tmp_path, rows=rows,
          drawn={"#2f6fb3": _points([20.0, 21.0, 22.0, 20.0], hi=4),
                 "#9aa5b1": _points([18.0, 19.0, 17.5, 18.0], hi=4),
                 "#2a9d8f": _points([80.0, 81.0], hi=4),
                 "#c9b8a8": _points([78.0, 79.0], hi=4)})
    assert crs._perf_abs_figure_points_unbound(tmp_path) == []


def test_decode_throughput_is_preferred_over_output_throughput(tmp_path):
    rows = (_row("010008", "2026-11-30T01:00:00+0800",
                 decode_b1={"candidate": {"decode_tok_s": 20.0, "out_tok_s": 5.0},
                            "baseline": {"decode_tok_s": 18.0, "out_tok_s": 4.0}}),
            _row("011820", "2026-11-30T01:20:00+0800",
                 decode_b1={"candidate": {"decode_tok_s": 21.0, "out_tok_s": 6.0},
                            "baseline": {"decode_tok_s": 19.0, "out_tok_s": 3.0}}))
    _tree(tmp_path, rows=rows,
          drawn={"#2f6fb3": _points([20.0, 21.0], hi=2),
                 "#9aa5b1": _points([18.0, 19.0], hi=2)})
    assert crs._perf_abs_figure_points_unbound(tmp_path) == []
    _tree(tmp_path, rows=rows,
          drawn={"#2f6fb3": _points([5.0, 6.0], hi=2),
                 "#9aa5b1": _points([4.0, 3.0], hi=2)})
    bad = crs._perf_abs_figure_points_unbound(tmp_path)
    assert bad and "plots" in bad[0]


def test_a_boolean_throughput_is_not_a_number(tmp_path):
    rows = (_row("010008", "2026-11-30T01:00:00+0800",
                 decode_b1={"candidate": {"decode_tok_s": True},
                            "baseline": {"decode_tok_s": 18.0}}),
            _row("011820", "2026-11-30T01:20:00+0800",
                 decode_b1={"candidate": {"decode_tok_s": 21.0},
                            "baseline": {"decode_tok_s": 19.0}}))
    _tree(tmp_path, rows=rows,
          drawn={"#2f6fb3": _points([21.0], indices=[2], hi=2),
                 "#9aa5b1": _points([18.0, 19.0], hi=2)})
    assert crs._perf_abs_figure_points_unbound(tmp_path) == []


def test_rows_are_read_in_created_at_order_not_directory_order(tmp_path):
    rows = (
        _row("015004", "2026-11-30T02:00:00+0800", **_both((22.0, 17.5), None)),
        _row("010008", "2026-11-30T01:00:00+0800", **_both((20.0, 18.0), None)),
    )
    _tree(tmp_path, rows=rows,
          drawn={"#2f6fb3": _points([20.0, 22.0], hi=2),
                 "#9aa5b1": _points([18.0, 17.5], hi=2)})
    assert crs._perf_abs_figure_points_unbound(tmp_path) == []
    _tree(tmp_path, rows=rows,
          drawn={"#2f6fb3": _points([22.0, 20.0], hi=2),
                 "#9aa5b1": _points([17.5, 18.0], hi=2)})
    assert crs._perf_abs_figure_points_unbound(tmp_path)
