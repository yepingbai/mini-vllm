"""The S2/S3 sweep figures must plot the rows ``summary.csv`` tabulates."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402

HEADER = "scenario,batch,prompt_len,out_tok_s,itl_p50_ms,ttft_p50_ms\n"
ROWS = (
    "S2,1,128,12.0,70.0,330.0\n"
    "S2,2,128,22.0,75.0,520.0\n"
    "S2,4,128,40.0,73.0,850.0\n"
    "S3,1,128,15.0,56.0,360.0\n"
    "S3,1,512,11.0,66.0,880.0\n"
)
LEFT, RIGHT, BASE = 62.0, 604.0, 316.0
S2_SCALE = 1.284
S3_SCALE = 0.0544
S2_TICKS = ((0.0, BASE), (100.0, BASE - 100 * S2_SCALE), (200.0, BASE - 200 * S2_SCALE))
S3_TICKS = ((0.0, BASE), (2000.0, BASE - 2000 * S3_SCALE), (4000.0, BASE - 4000 * S3_SCALE))
BLUE, RED = "#2f6fb3", "#c8553d"


def _columns(values, lo, hi):
    return [LEFT + (value - lo) / (hi - lo) * (RIGHT - LEFT) for value in values]


def _svg(points, ticks, labels=None):
    labels = labels or {}
    body = []
    for value, grid in ticks:
        body.append(f'<line x1="{LEFT}" y1="{grid:.1f}" x2="{RIGHT}" y2="{grid:.1f}" '
                    'stroke="#e5e7eb"/>')
        body.append(f'<text x="54" y="{grid + 4:.1f}" text-anchor="end" '
                    f'fill="#52606d">{labels.get(value, f"{value:g}")}</text>')
    body.append(f'<line x1="{LEFT}" y1="{BASE:.1f}" x2="{RIGHT}" y2="{BASE:.1f}" '
                'stroke="#9aa5b1"/>')
    for fill, series in points.items():
        for cx, cy in series:
            body.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="3" fill="{fill}"/>')
    return '<svg xmlns="http://www.w3.org/2000/svg">' + "".join(body) + "</svg>"


def _s2_picture(values=((12.0, 70.0), (22.0, 75.0), (40.0, 73.0)), batches=(1, 2, 4)):
    columns = _columns(batches, 1, 4)
    return _svg({BLUE: [(cx, BASE - out * S2_SCALE) for cx, (out, _) in zip(columns, values)],
                 RED: [(cx, BASE - itl * S2_SCALE) for cx, (_, itl) in zip(columns, values)]},
                S2_TICKS)


def _s3_picture(values=(360.0, 880.0), prompts=(128, 512)):
    columns = _columns(prompts, 128, 512)
    return _svg({BLUE: [(cx, BASE - value * S3_SCALE) for cx, value in zip(columns, values)]},
                S3_TICKS, labels={0.0: "0", 2000.0: "2k", 4000.0: "4k"})


def _tree(root, csv_body=None, s2=None, s3=None, write_figs=("s2_batch.svg", "s3_prompt.svg")):
    results = Path(root) / "benchmarks" / "results"
    (results / "figs").mkdir(parents=True, exist_ok=True)
    if csv_body is not False:
        (results / "summary.csv").write_text(csv_body or HEADER + ROWS)
    if "s2_batch.svg" in write_figs:
        (results / "figs" / "s2_batch.svg").write_text(s2 if s2 is not None else _s2_picture())
    if "s3_prompt.svg" in write_figs:
        (results / "figs" / "s3_prompt.svg").write_text(s3 if s3 is not None else _s3_picture())


def test_the_real_figures_plot_the_archive():
    assert crs._sweep_figures_are_the_summary_rows_unbound(ROOT) == []


def test_agreeing_figures_pass(tmp_path):
    _tree(tmp_path)
    assert crs._sweep_figures_are_the_summary_rows_unbound(tmp_path) == []


def test_missing_figures_are_silent(tmp_path):
    _tree(tmp_path, write_figs=())
    assert crs._sweep_figures_are_the_summary_rows_unbound(tmp_path) == []


def test_a_missing_summary_is_silent(tmp_path):
    _tree(tmp_path, csv_body=False)
    assert crs._sweep_figures_are_the_summary_rows_unbound(tmp_path) == []


def test_a_figure_without_ticks_is_silent(tmp_path):
    _tree(tmp_path, s2=_svg({BLUE: [(62.0, 282.0)]}, ()))
    assert crs._sweep_figures_are_the_summary_rows_unbound(tmp_path) == []


def test_a_point_that_plots_another_value_is_a_contradiction(tmp_path):
    _tree(tmp_path, s2=_s2_picture(values=((12.0, 70.0), (22.0, 95.0), (40.0, 73.0))))
    bad = crs._sweep_figures_are_the_summary_rows_unbound(tmp_path)
    assert bad and "itl_p50_ms" in bad[0] and "plots" in bad[0]


def test_a_point_in_the_wrong_column_is_a_contradiction(tmp_path):
    columns = _columns([1, 2, 4], 1, 4)
    _tree(tmp_path, s2=_svg({BLUE: [(columns[0], BASE - 12.0 * S2_SCALE),
                                    (columns[1] + 4.0, BASE - 22.0 * S2_SCALE),
                                    (columns[2], BASE - 40.0 * S2_SCALE)],
                             RED: [(cx, BASE - itl * S2_SCALE) for cx, itl in
                                   zip(columns, (70.0, 75.0, 73.0))]}, S2_TICKS))
    bad = crs._sweep_figures_are_the_summary_rows_unbound(tmp_path)
    assert bad and "column" in bad[0]


def test_an_extra_point_is_a_contradiction(tmp_path):
    columns = _columns([1, 2, 4], 1, 4)
    _tree(tmp_path, s2=_svg({BLUE: [(cx, BASE - out * S2_SCALE) for cx, out in
                                    zip(columns, (12.0, 22.0, 40.0))] + [(604.0, 282.0)],
                             RED: [(cx, BASE - itl * S2_SCALE) for cx, itl in
                                   zip(columns, (70.0, 75.0, 73.0))]}, S2_TICKS))
    bad = crs._sweep_figures_are_the_summary_rows_unbound(tmp_path)
    assert bad and "over 3 S2 rows" in bad[0]


def test_a_missing_series_is_a_contradiction(tmp_path):
    columns = _columns([1, 2, 4], 1, 4)
    _tree(tmp_path, s2=_svg({BLUE: [(cx, BASE - out * S2_SCALE) for cx, out in
                                    zip(columns, (12.0, 22.0, 40.0))]}, S2_TICKS))
    bad = crs._sweep_figures_are_the_summary_rows_unbound(tmp_path)
    assert bad and "draws 0 itl_p50_ms points" in bad[0]


def test_a_blank_cell_is_not_a_point(tmp_path):
    body = HEADER + ROWS.replace("S2,2,128,22.0,75.0,520.0", "S2,2,128,,75.0,520.0")
    columns = _columns([1, 4], 1, 4)
    _tree(tmp_path, csv_body=body,
          s2=_svg({BLUE: [(cx, BASE - out * S2_SCALE) for cx, out in zip(columns, (12.0, 40.0))],
                   RED: [(cx, BASE - itl * S2_SCALE) for cx, itl in
                         zip(_columns([1, 2, 4], 1, 4), (70.0, 75.0, 73.0))]}, S2_TICKS))
    assert crs._sweep_figures_are_the_summary_rows_unbound(tmp_path) == []


def test_a_prefill_point_that_plots_another_ttft_is_a_contradiction(tmp_path):
    _tree(tmp_path, s3=_s3_picture(values=(360.0, 1200.0)))
    bad = crs._sweep_figures_are_the_summary_rows_unbound(tmp_path)
    assert bad and "ttft_p50_ms" in bad[0]


def test_rows_from_another_scenario_are_not_points(tmp_path):
    body = HEADER + ROWS + "S1,1,128,13.0,62.0,376.0\n" + "S1,8,128,49.0,104.0,1934.0\n"
    _tree(tmp_path, csv_body=body)
    assert crs._sweep_figures_are_the_summary_rows_unbound(tmp_path) == []


def test_rows_are_read_in_numeric_order_not_file_order(tmp_path):
    body = HEADER + ("S2,4,128,40.0,73.0,850.0\n"
                     "S2,1,128,12.0,70.0,330.0\n"
                     "S2,2,128,22.0,75.0,520.0\n"
                     "S3,1,512,11.0,66.0,880.0\n"
                     "S3,1,128,15.0,56.0,360.0\n")
    _tree(tmp_path, csv_body=body)
    assert crs._sweep_figures_are_the_summary_rows_unbound(tmp_path) == []
