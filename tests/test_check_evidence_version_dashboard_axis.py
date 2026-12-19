"""A216 -- the cycle axis a snapshot board prints must be the curve it sits on."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce

POINTS = [
    {"n": 1, "run_id": "20261130-004831", "created_at": "2026-11-30T00:55:53+0800"},
    {"n": 2, "run_id": "011820", "created_at": "2026-11-30T01:41:24+0800"},
]


def _head(point, n=None, run=None, stamp=None):
    n = point["n"] if n is None else n
    run = point["run_id"] if run is None else run
    if stamp is None:
        stamp = "%s %s" % (point["created_at"][5:10], point["created_at"][11:16])
    return '<th title="%s · %s">#%d</th>' % (run, stamp, n)


def _board(points=None, heads=None):
    points = points if points is not None else POINTS
    heads = heads if heads is not None else [_head(p) for p in points]
    return ('<table class="heat"><thead><tr><th class="rowhead">case</th>%s</tr></thead>'
            '<tbody></tbody></table>' % "".join(heads))


def _bundle(tmp_path, points=None, text=None, name="v001", board=True, trend=True):
    vdir = tmp_path / "benchmarks" / "results" / "versions" / name
    vdir.mkdir(parents=True, exist_ok=True)
    if board:
        (vdir / "dashboard.html").write_text(text if text is not None else _board(points),
                                             encoding="utf-8")
    if trend:
        (vdir / "trend.json").write_text(
            json.dumps({"points": points if points is not None else POINTS}), encoding="utf-8")


def _scan(tmp_path):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    rep = []
    counts = []
    ce.check_version_dashboard_axis(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_an_axis_its_curve_places_is_clean(tmp_path):
    _bundle(tmp_path)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 2, 6, 0]


def test_a_column_headed_with_the_neighbouring_run_fires(tmp_path):
    heads = [_head(POINTS[0]), _head(POINTS[1], run="20261130-004831")]
    _bundle(tmp_path, text=_board(heads=heads))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 2, 6, 1]
    assert rep[0]["check"] == "A216-dashboard-axis"
    assert rep[0]["level"] == "WARN"
    assert "#2 is headed '20261130-004831' but the curve's point of that ordinal is '011820'" in rep[0]["msg"]


def test_an_ordinal_the_curve_never_reached_fires(tmp_path):
    heads = [_head(POINTS[0]), _head(POINTS[1]), '<th title="011820 · 11-30 01:41">#9</th>']
    _bundle(tmp_path, text=_board(heads=heads))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 3, 7, 1]
    assert "the axis carries #9 but the curve holds no such point" in rep[0]["msg"]


def test_a_minute_copied_from_another_point_fires(tmp_path):
    heads = [_head(POINTS[0], stamp="11-30 01:41"), _head(POINTS[1])]
    _bundle(tmp_path, text=_board(heads=heads))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 2, 6, 1]
    assert "#1 is headed '11-30 01:41' but its point was recorded at '11-30 00:55'" in rep[0]["msg"]


def test_an_axis_that_skips_an_ordinal_fires(tmp_path):
    third = {"n": 3, "run_id": "031005", "created_at": "2026-11-30T03:24:35+0800"}
    points = [POINTS[0], third]
    _bundle(tmp_path, points=points, text=_board(points=points))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 2, 6, 1]
    assert "#3 follows #1 on the axis" in rep[0]["msg"]


def test_a_point_without_a_timestamp_fires(tmp_path):
    points = [dict(POINTS[0], created_at=""),
              {"n": 2, "run_id": "011820", "created_at": "2026-11-30T01:41:24+0800"}]
    _bundle(tmp_path, points=points, text=_board(points=points))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 2, 6, 1]
    assert "#1 names a point whose created_at is not a timestamp" in rep[0]["msg"]


def test_a_header_without_a_run_and_a_minute_fires_twice(tmp_path):
    heads = [_head(POINTS[0]), '<th title="011820">#2</th>']
    _bundle(tmp_path, text=_board(heads=heads))
    rep, counts = _scan(tmp_path)
    assert counts == [1, 2, 6, 1]
    assert "#2 is headed '' but its point was recorded at" in rep[0]["msg"]


def test_the_headings_need_not_start_at_the_first_point(tmp_path):
    later = [{"n": 276, "run_id": "195517", "created_at": "2026-12-02T19:53:04+0800"},
             {"n": 277, "run_id": "200128", "created_at": "2026-12-02T20:07:11+0800"}]
    _bundle(tmp_path, points=later, text=_board(points=later))
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 2, 6, 0]


def test_a_bundle_without_a_board_is_skipped(tmp_path):
    _bundle(tmp_path, board=False)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_bundle_without_a_readable_curve_is_skipped(tmp_path):
    _bundle(tmp_path, name="v001", trend=False)
    vdir = tmp_path / "benchmarks" / "results" / "versions" / "v002"
    vdir.mkdir(parents=True, exist_ok=True)
    (vdir / "dashboard.html").write_text(_board(), encoding="utf-8")
    (vdir / "trend.json").write_text("{not json", encoding="utf-8")
    _bundle(tmp_path, name="v003", points=[], text=_board(heads=[_head(POINTS[0])]))
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_board_with_no_headings_is_skipped(tmp_path):
    _bundle(tmp_path, text='<table class="heat"><thead><tr></tr></thead></table>')
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_two_broken_boards_are_two_findings(tmp_path):
    heads = [_head(POINTS[0], run="033005")]
    _bundle(tmp_path, name="v001", text=_board(heads=heads))
    _bundle(tmp_path, name="v002", points=POINTS, text=_board(points=POINTS))
    rep, counts = _scan(tmp_path)
    assert counts == [2, 3, 9, 1]
    assert [r["check"] for r in rep] == ["A216-dashboard-axis"]
    assert rep[0]["cycle"] == "v001"
