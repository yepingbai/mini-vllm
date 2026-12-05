"""A209 -- a snapshot board's cycle table rows must be its own trend points."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _point(run_id, n, index=1.0969167441521719, decision="accepted",
           created="2026-11-30T00:55:53+0800"):
    return {"run_id": run_id, "n": n, "perf_index": index, "decision": decision,
            "created_at": created}


def _bundle(tmp_path, points, rows, name="v001", trend=True):
    vdir = tmp_path / "benchmarks" / "results" / "versions" / name
    vdir.mkdir(parents=True, exist_ok=True)
    if trend:
        (vdir / "trend.json").write_text(json.dumps({"points": points}), encoding="utf-8")
    head = '<table><tr><th>#</th><th>cycle</th></tr>'
    (vdir / "dashboard.html").write_text(head + "".join(rows) + "</table>", encoding="utf-8")


def _row(run_id, n="1", index="1.097", created="11-30 00:55", label="\u5408\u5165"):
    return ('<tr><td class="num">%s</td><td class="mono"><a href="#cycle-%s">%s</a></td>'
            '<td class="mono muted">%s</td><td><span class="pill">%s</span></td>'
            '<td class="num">%s</td><td>reason</td></tr>' % (n, run_id, run_id, created, label, index))


def _scan(tmp_path):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    rep = []
    counts = []
    ce.check_version_dashboard_rows(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def _clean(tmp_path):
    _bundle(tmp_path, [_point("r1", 1)], [_row("r1")])


def test_a_table_that_is_its_curve_is_clean(tmp_path):
    _clean(tmp_path)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 4, 0]


def test_a_shifted_ordinate_fires(tmp_path):
    _clean(tmp_path)
    _bundle(tmp_path, [_point("r1", 1)], [_row("r1", n="2")])
    rep, counts = _scan(tmp_path)
    assert counts == [1, 1, 4, 1]
    assert rep[0]["check"] == "A209-dashboard-rows"
    assert rep[0]["level"] == "WARN"
    assert "ordinate '2' is not the point's n=1" in rep[0]["msg"]


def test_a_rounded_index_fires(tmp_path):
    _clean(tmp_path)
    _bundle(tmp_path, [_point("r1", 1)], [_row("r1", index="1.096")])
    rep, counts = _scan(tmp_path)
    assert counts == [1, 1, 4, 1]
    assert "perf_index '1.096' is not the point's '1.097'" in rep[0]["msg"]


def test_an_index_printed_where_the_point_has_none_fires(tmp_path):
    _clean(tmp_path)
    _bundle(tmp_path, [_point("r1", 1, index=None)], [_row("r1", index="1.000")])
    rep, counts = _scan(tmp_path)
    assert counts == [1, 1, 4, 1]
    assert "perf_index '1.000' is not the point's '\u2014'" in rep[0]["msg"]


def test_a_dash_where_the_point_has_no_index_is_clean(tmp_path):
    _clean(tmp_path)
    _bundle(tmp_path, [_point("r1", 1, index=None)], [_row("r1", index="\u2014")])
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 4, 0]


def test_a_shifted_timestamp_fires(tmp_path):
    _clean(tmp_path)
    _bundle(tmp_path, [_point("r1", 1)], [_row("r1", created="11-30 00:56")])
    rep, counts = _scan(tmp_path)
    assert counts == [1, 1, 4, 1]
    assert "timestamp '11-30 00:56' is not the point's '11-30 00:55'" in rep[0]["msg"]


def test_a_stale_decision_pill_fires(tmp_path):
    _clean(tmp_path)
    _bundle(tmp_path, [_point("r1", 1)], [_row("r1", label="\u5426\u51b3")])
    rep, counts = _scan(tmp_path)
    assert counts == [1, 1, 4, 1]
    assert "decision pill '\u5426\u51b3' is not the point's 'accepted'" in rep[0]["msg"]


def test_an_inconclusive_point_must_read_buqueding(tmp_path):
    _clean(tmp_path)
    _bundle(tmp_path, [_point("r1", 1, decision="inconclusive")],
            [_row("r1", label="\u4e0d\u786e\u5b9a")])
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 4, 0]


def test_a_row_naming_no_point_fires(tmp_path):
    _clean(tmp_path)
    _bundle(tmp_path, [_point("r1", 1)], [_row("r9")])
    rep, counts = _scan(tmp_path)
    assert counts == [1, 0, 1, 1]
    assert "a row names `r9`, which the bundle's curve does not hold" in rep[0]["msg"]


def test_a_bundle_without_a_curve_is_skipped(tmp_path):
    _clean(tmp_path)
    _bundle(tmp_path, [_point("r1", 1)], [_row("r1", n="9")], name="v002", trend=False)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 4, 0]


def test_a_table_header_row_is_not_a_cycle_row(tmp_path):
    _clean(tmp_path)
    _bundle(tmp_path, [_point("r1", 1)],
            ['<tr><td>#</td><td>cycle</td><td>time</td><td>decision</td><td>index</td></tr>',
             _row("r1")])
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 4, 0]


def test_only_the_drifting_row_is_counted(tmp_path):
    _bundle(tmp_path, [_point("r1", 1), _point("r2", 2, index=1.0, decision="rejected")],
            [_row("r1"),
             _row("r2", n="2", index="1.000", label="\u5426\u51b3"),
             _row("r1", created="11-30 00:56")])
    rep, counts = _scan(tmp_path)
    assert counts == [3, 3, 12, 1]
    assert len(rep) == 1
    assert rep[0]["msg"].startswith("benchmarks/results/versions/v001 renders a cycle table")
