"""Tests for the arm that reads the threads figure back into summary.csv."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_threads_figure_plots_the_rows_it_plots_unbound"
SVG = (ROOT / "benchmarks" / "results" / "figs" / "s1_threads.svg").read_text(encoding="utf-8")

HEADER = ("scenario,tier,model,dtype,device,threads,batch,prompt_len,output_len,"
          "n_requests,wall_s,out_tok_s,status")
ROWS = [
    "S1,core,Qwen3-0.6B,float32,cpu,8,1,128,32,1,2.324,13.769,ok",
    "S1,core,Qwen3-0.6B,float32,cpu,16,1,128,32,1,2.180,14.679,ok",
    "S1,core,Qwen3-0.6B,float32,cpu,32,1,128,32,1,14.849,2.155,ok",
    "S1,core,Qwen3-0.6B,float32,cpu,8,8,128,32,8,5.162,49.593,ok",
    "S1,core,Qwen3-0.6B,float32,cpu,16,8,128,32,8,4.938,51.843,ok",
    "S1,core,Qwen3-0.6B,float32,cpu,32,8,128,32,8,7.454,34.344,ok",
]


def _module():
    spec = importlib.util.spec_from_file_location(
        "release_state_under_test", ROOT / "scripts" / "check_release_state.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def arm():
    return getattr(_module(), ARM)


def _root(tmp_path: Path, svg: str | None = None, rows: list[str] | None = None,
          drop_svg: bool = False) -> Path:
    results = tmp_path / "benchmarks" / "results"
    (results / "figs").mkdir(parents=True, exist_ok=True)
    if not drop_svg:
        (results / "figs" / "s1_threads.svg").write_text(
            SVG if svg is None else svg, encoding="utf-8")
    body = ROWS if rows is None else rows
    (results / "summary.csv").write_text("\n".join([HEADER, *body]) + "\n", encoding="utf-8")
    return tmp_path


def _swap(text: str, old: str, new: str) -> str:
    return text.replace(old, new)


def test_the_figure_is_the_csv(arm, tmp_path):
    assert arm(_root(tmp_path)) == []


def test_b1_point_is_the_csv(arm, tmp_path):
    svg = _swap(SVG, "62.0,231.6", "62.0,200.0")
    bad = arm(_root(tmp_path, svg=svg))
    assert len(bad) == 1 and "B=1 at 8 threads" in bad[0]


def test_b8_point_is_the_csv(arm, tmp_path):
    svg = _swap(SVG, "62.0,63.9", "62.0,100.0")
    bad = arm(_root(tmp_path, svg=svg))
    assert len(bad) == 1 and "B=8 at 8 threads" in bad[0]


def test_middle_thread_point_is_the_csv(arm, tmp_path):
    svg = _swap(SVG, "242.7,227.3", "242.7,210.0")
    bad = arm(_root(tmp_path, svg=svg))
    assert len(bad) == 1 and "at 16 threads" in bad[0]


def test_csv_value_moves_the_figure(arm, tmp_path):
    rows = [line.replace("13.769", "99.0") if ",8,1," in line else line for line in ROWS]
    bad = arm(_root(tmp_path, rows=rows))
    assert len(bad) == 1 and "13.76" in bad[0]


def test_csv_row_of_another_thread_is_not_used(arm, tmp_path):
    rows = [line.replace("51.843", "99.0") if ",16,8," in line else line for line in ROWS]
    bad = arm(_root(tmp_path, rows=rows))
    assert len(bad) == 1 and "B=8 at 16 threads" in bad[0]


def test_plotted_value_within_tolerance_passes(arm, tmp_path):
    rows = [line.replace("13.769", "13.800") if ",8,1," in line else line for line in ROWS]
    assert arm(_root(tmp_path, rows=rows)) == []


def test_plotted_value_beyond_tolerance_breaks(arm, tmp_path):
    rows = [line.replace("13.769", "13.900") if ",8,1," in line else line for line in ROWS]
    assert len(arm(_root(tmp_path, rows=rows))) == 1


def test_missing_figure_is_not_judged(arm, tmp_path):
    assert arm(_root(tmp_path, drop_svg=True)) == []


def test_figure_without_polylines_is_not_judged(arm, tmp_path):
    svg = SVG.replace("<polyline", "<g").replace("</polyline>", "</g>")
    assert arm(_root(tmp_path, svg=svg)) == []


def test_figure_without_x_ticks_is_not_judged(arm, tmp_path):
    svg = SVG
    for label in ("10", "20", "30"):
        svg = svg.replace('<text x="%s" y="314"' % {"10": "107.2", "20": "333.0",
                                                    "30": "558.8"}[label], '<text y="314"')
    assert arm(_root(tmp_path, svg=svg)) == []


def test_figure_without_legend_is_not_judged(arm, tmp_path):
    svg = SVG.replace('<text x="534" y="44" fill="#1f2933">B=1</text>', "")
    assert arm(_root(tmp_path, svg=svg)) == []


def test_csv_without_s1_rows_is_not_judged(arm, tmp_path):
    rows = [line.replace("S1,", "S2,", 1) for line in ROWS]
    assert arm(_root(tmp_path, rows=rows)) == []


def test_csv_row_the_figure_does_not_plot_is_not_needed(arm, tmp_path):
    rows = [line for line in ROWS if ",32,1," not in line]
    assert arm(_root(tmp_path, rows=rows)) == []


def test_every_point_is_read(arm, tmp_path):
    rows = [line.rsplit(",", 2)[0] + ",99.0,ok" for line in ROWS]
    assert len(arm(_root(tmp_path, rows=rows))) == 6


def test_the_real_archive_still_passes(arm):
    assert arm(ROOT) == []


def test_the_arm_is_wired_into_the_checker():
    text = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    call = ("    bad_threads_figure_plots_its_rows = "
            "_threads_figure_plots_the_rows_it_plots_unbound(root)\n")
    assert call in text
    assert "a figure plots a number its own table does not: " in text
