"""A257 -- a sweep figure's markers must sit on the line they annotate."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce

FRAME = ('<line x1="62" y1="296" x2="604" y2="296" stroke="#9aa5b1" stroke-width="1"/>'
         '<line x1="62" y1="34" x2="62" y2="296" stroke="#9aa5b1" stroke-width="1"/>')


def _svg(points, marks, frame=FRAME):
    body = frame
    for pts in points:
        body += '<polyline points="%s" fill="none"/>' % " ".join("%s,%s" % p for p in pts)
    for cx, cy in marks:
        body += '<circle cx="%s" cy="%s" r="3"/>' % (cx, cy)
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
    ce.check_sweep_figure_geometry(rep, [_repo(tmp_path, files)], counts)
    return rep, counts


def test_counts_start_at_zero(tmp_path):
    rep, counts = _scan(tmp_path, {})
    assert counts == [0, 0, 0, 0, 0]
    assert rep == []


def test_aligned_markers_are_clean(tmp_path):
    rep, counts = _scan(tmp_path, {"s1_threads": _svg([[(62, 200), (604, 100)]], [(62, 200), (604, 100)])})
    assert counts == [1, 2, 2, 0, 0]
    assert rep == []


def test_displaced_marker_warns(tmp_path):
    rep, counts = _scan(tmp_path, {"s2_batch": _svg([[(62, 200)]], [(62, 100)])})
    assert counts == [1, 1, 1, 1, 0]
    assert len(rep) == 1
    assert rep[0]["check"] == "A257-sweep-figure-geometry"
    assert rep[0]["level"] == "WARN"


def test_vertex_outside_frame_warns(tmp_path):
    rep, counts = _scan(tmp_path, {"s3_prompt": _svg([[(62, 500)]], [(62, 500)])})
    assert counts == [1, 1, 1, 0, 1]
    assert len(rep) == 1


def test_two_polylines_pair_in_document_order(tmp_path):
    rep, counts = _scan(tmp_path, {"s2_batch": _svg([[(62, 200)], [(604, 100)]], [(62, 200), (604, 100)])})
    assert counts == [1, 2, 2, 0, 0]
    assert rep == []


def test_marker_count_short_is_not_an_offender(tmp_path):
    rep, counts = _scan(tmp_path, {"s1_threads": _svg([[(62, 200), (604, 100)]], [(62, 200)])})
    assert counts == [1, 2, 1, 0, 0]
    assert rep == []


def test_missing_frame_makes_no_claim(tmp_path):
    rep, counts = _scan(tmp_path, {"s2_batch": _svg([[(62, 200)]], [(62, 100)], frame="")})
    assert counts == [0, 0, 0, 0, 0]
    assert rep == []


def test_missing_polyline_makes_no_claim(tmp_path):
    rep, counts = _scan(tmp_path, {"s2_batch": _svg([], [(62, 100)])})
    assert counts == [0, 0, 0, 0, 0]


def test_missing_marker_makes_no_claim(tmp_path):
    rep, counts = _scan(tmp_path, {"s2_batch": _svg([[(62, 200)]], [])})
    assert counts == [0, 0, 0, 0, 0]


def test_other_figure_names_are_ignored(tmp_path):
    rep, counts = _scan(tmp_path, {"perf_abs": _svg([[(62, 200)]], [(62, 100)])})
    assert counts == [0, 0, 0, 0, 0]
    assert rep == []


def test_message_names_the_figure(tmp_path):
    rep, _ = _scan(tmp_path, {"s1_threads": _svg([[(62, 200)]], [(62, 100)])})
    assert "s1_threads.svg" in rep[0]["msg"]


def test_message_points_at_the_figure(tmp_path):
    rep, _ = _scan(tmp_path, {"s1_threads": _svg([[(62, 200)]], [(62, 100)])})
    assert rep[0]["path"].endswith(os.path.join("figs", "s1_threads.svg"))


def test_edge_vertex_is_inside(tmp_path):
    rep, counts = _scan(tmp_path, {"s1_threads": _svg([[(62, 34), (604, 296)]], [(62, 34), (604, 296)])})
    assert counts == [1, 2, 2, 0, 0]


def test_missing_ledger_root_is_silent(tmp_path):
    rep = []
    counts = []
    ce.check_sweep_figure_geometry(rep, [str(tmp_path / "nope.json")], counts)
    assert counts == [0, 0, 0, 0, 0]
    assert rep == []
