"""A259 -- a figure's legend must name the curve it is coloured like."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce

BLUE = "#2f6fb3"
RED = "#c8553d"


def _svg(curves, entries):
    body = ""
    for colour in curves:
        body += '<polyline points="62,200 604,100" fill="none" stroke="%s" stroke-width="2.2"/>' % colour
    for colour, label in entries:
        body += ('<line x1="508" y1="40" x2="528" y2="40" stroke="%s" stroke-width="2.4"/>'
                 '<text x="534" y="44">%s</text>' % (colour, label))
    return "<svg>%s</svg>" % body


def _repo(tmp_path, files):
    root = tmp_path / "repo"
    (root / "benchmarks" / "ledger").mkdir(parents=True)
    figs = root / "benchmarks" / "results" / "figs"
    figs.mkdir(parents=True)
    for name, body in files.items():
        (figs / (name + ".svg")).write_text(body, encoding="utf-8")
    return str(root / "benchmarks" / "ledger" / "x.json")


def _scan(tmp_path, files):
    rep = []
    counts = []
    ce.check_figure_legend_binding(rep, [_repo(tmp_path, files)], counts)
    return rep, counts


def test_counts_start_at_zero(tmp_path):
    rep, counts = _scan(tmp_path, {})
    assert counts == [0, 0, 0, 0, 0]
    assert rep == []


def test_bound_legend_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, {"s2_batch": _svg([BLUE, RED], [(BLUE, "out tok/s"), (RED, "ITL")])})
    assert counts == [1, 2, 2, 0, 1]
    assert rep == []


def test_swapped_swatch_warns(tmp_path):
    rep, counts = _scan(tmp_path, {"s2_batch": _svg([BLUE, RED], [(RED, "out tok/s"), (BLUE, "ITL")])})
    assert counts == [1, 2, 0, 2, 1]
    assert len(rep) == 2
    assert rep[0]["check"] == "A259-figure-legend-binding"
    assert rep[0]["level"] == "WARN"


def test_surplus_entry_warns(tmp_path):
    rep, counts = _scan(tmp_path, {"s3_prompt": _svg([BLUE], [(BLUE, "ttft"), (RED, "ghost")])})
    assert counts == [1, 2, 1, 1, 0]
    assert len(rep) == 1


def test_missing_entry_warns_only_on_count(tmp_path):
    rep, counts = _scan(tmp_path, {"perf_trend": _svg([BLUE, RED], [(BLUE, "accepted")])})
    assert counts == [1, 1, 1, 0, 0]
    assert rep == []


def test_case_of_colour_is_ignored(tmp_path):
    rep, counts = _scan(tmp_path, {"perf_abs": _svg([BLUE], [("#2F6FB3", "B1")])})
    assert counts == [1, 1, 1, 0, 1]
    assert rep == []


def test_no_legend_makes_no_claim(tmp_path):
    rep, counts = _scan(tmp_path, {"perf_abs": _svg([BLUE], [])})
    assert counts == [0, 0, 0, 0, 0]
    assert rep == []


def test_no_curve_makes_no_claim(tmp_path):
    rep, counts = _scan(tmp_path, {"perf_abs": _svg([], [(BLUE, "B1")])})
    assert counts == [0, 0, 0, 0, 0]
    assert rep == []


def test_other_figure_names_are_ignored(tmp_path):
    rep, counts = _scan(tmp_path, {"mystery": _svg([BLUE], [(RED, "x")])})
    assert counts == [0, 0, 0, 0, 0]
    assert rep == []


def test_message_names_the_label_and_colours(tmp_path):
    rep, _ = _scan(tmp_path, {"s1_threads": _svg([BLUE], [(RED, "B=1")])})
    assert "B=1" in rep[0]["msg"]
    assert RED in rep[0]["msg"]
    assert BLUE in rep[0]["msg"]


def test_message_points_at_the_figure(tmp_path):
    rep, _ = _scan(tmp_path, {"s1_threads": _svg([BLUE], [(RED, "B=1")])})
    assert rep[0]["path"].endswith(os.path.join("figs", "s1_threads.svg"))


def test_each_figure_counted_alone(tmp_path):
    rep, counts = _scan(tmp_path, {"s1_threads": _svg([BLUE], [(BLUE, "a")]),
                                   "s2_batch": _svg([BLUE], [(RED, "b")])})
    assert counts == [2, 2, 1, 1, 2]
    assert {r["cycle"] for r in rep} == {"figs"}


def test_all_five_pages_are_read(tmp_path):
    files = {n: _svg([BLUE], [(BLUE, "x")]) for n in
             ("s1_threads", "s2_batch", "s3_prompt", "perf_abs", "perf_trend")}
    rep, counts = _scan(tmp_path, files)
    assert counts == [5, 5, 5, 0, 5]
    assert rep == []


def test_missing_ledger_root_is_silent(tmp_path):
    rep = []
    counts = []
    ce.check_figure_legend_binding(rep, [str(tmp_path / "nope.json")], counts)
    assert counts == [0, 0, 0, 0, 0]
    assert rep == []
