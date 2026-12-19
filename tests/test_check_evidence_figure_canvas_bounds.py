"""A261 -- a figure must draw inside the canvas it declares."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce

HEAD = '<svg xmlns="http://www.w3.org/2000/svg" width="620" height="340" viewBox="0 0 620 340">'


def _svg(body="", head=HEAD):
    return "%s%s</svg>" % (head, body)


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
    ce.check_figure_canvas_bounds(rep, [_repo(tmp_path, files)], counts)
    return rep, counts


def test_counts_start_at_zero(tmp_path):
    rep, counts = _scan(tmp_path, {})
    assert counts == [0, 0, 0, 0, 0]
    assert rep == []


def test_marks_inside_are_clean(tmp_path):
    body = '<text x="310" y="20">t</text><circle cx="62" cy="200"/><polyline points="62,200 604,100"/>'
    rep, counts = _scan(tmp_path, {"s1_threads": _svg(body)})
    assert counts == [1, 4, 4, 0, 1]
    assert rep == []


def test_mark_outside_warns(tmp_path):
    rep, counts = _scan(tmp_path, {"s2_batch": _svg('<circle cx="700" cy="200"/>')})
    assert counts == [1, 1, 0, 1, 1]
    assert len(rep) == 1
    assert rep[0]["check"] == "A261-figure-canvas-bounds"
    assert rep[0]["level"] == "WARN"


def test_vertex_outside_warns(tmp_path):
    rep, counts = _scan(tmp_path, {"s3_prompt": _svg('<polyline points="62,200 604,400"/>')})
    assert counts == [1, 2, 1, 1, 1]
    assert len(rep) == 1


def test_viewbox_mismatch_warns(tmp_path):
    head = '<svg xmlns="http://www.w3.org/2000/svg" width="620" height="340" viewBox="0 0 620 360">'
    rep, counts = _scan(tmp_path, {"perf_abs": _svg('<text x="10" y="10">t</text>', head)})
    assert counts == [1, 1, 1, 0, 0]
    assert len(rep) == 1
    assert "viewBox" in rep[0]["msg"]


def test_edge_coordinate_is_inside(tmp_path):
    rep, counts = _scan(tmp_path, {"s1_threads": _svg('<circle cx="620" cy="340"/>')})
    assert counts == [1, 1, 1, 0, 1]


def test_negative_coordinate_warns(tmp_path):
    rep, counts = _scan(tmp_path, {"s1_threads": _svg('<text x="-20" y="10">t</text>')})
    assert counts == [1, 1, 0, 1, 1]
    assert len(rep) == 1


def test_rule_ends_are_checked(tmp_path):
    rep, counts = _scan(tmp_path, {"s1_threads": _svg('<line x1="62" y1="900" x2="604" y2="296"/>')})
    assert counts == [1, 1, 0, 1, 1]


def test_other_figure_names_are_ignored(tmp_path):
    rep, counts = _scan(tmp_path, {"mystery": _svg('<circle cx="700" cy="200"/>')})
    assert counts == [0, 0, 0, 0, 0]


def test_non_numeric_canvas_is_skipped(tmp_path):
    head = '<svg width="wide" height="340" viewBox="0 0 620 340">'
    rep, counts = _scan(tmp_path, {"s1_threads": _svg('<circle cx="700" cy="200"/>', head)})
    assert counts == [0, 0, 0, 0, 0]


def test_message_names_the_figure_and_place(tmp_path):
    rep, _ = _scan(tmp_path, {"perf_trend": _svg('<circle cx="700" cy="200"/>')})
    assert "perf_trend.svg" in rep[0]["msg"]
    assert "700" in rep[0]["msg"]


def test_message_points_at_the_figure(tmp_path):
    rep, _ = _scan(tmp_path, {"perf_trend": _svg('<circle cx="700" cy="200"/>')})
    assert rep[0]["path"].endswith(os.path.join("figs", "perf_trend.svg"))


def test_all_five_pages_are_read(tmp_path):
    files = {n: _svg('<circle cx="62" cy="200"/>') for n in
             ("s1_threads", "s2_batch", "s3_prompt", "perf_abs", "perf_trend")}
    rep, counts = _scan(tmp_path, files)
    assert counts == [5, 5, 5, 0, 5]
    assert rep == []


def test_missing_ledger_root_is_silent(tmp_path):
    rep = []
    counts = []
    ce.check_figure_canvas_bounds(rep, [str(tmp_path / "nope.json")], counts)
    assert counts == [0, 0, 0, 0, 0]
    assert rep == []
