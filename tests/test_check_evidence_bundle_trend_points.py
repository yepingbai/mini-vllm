"""A229 -- every plot point a version bundle publishes must resolve to its ledger row."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _row(tmp_path, run_id, perf_index=1.05, decision="accepted", cumulative=None):
    path = tmp_path / "benchmarks" / "ledger" / ("%s.json" % run_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    row = {"run_id": run_id, "perf_index": perf_index, "decision": decision}
    if cumulative is not None:
        row["cumulative"] = cumulative
    path.write_text(json.dumps(row), encoding="utf-8")
    return path


def _bundle(tmp_path, name, points=None, payload="auto"):
    path = tmp_path / "benchmarks" / "results" / "versions" / name / "trend.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    if payload != "auto":
        path.write_text(payload, encoding="utf-8")
    else:
        path.write_text(json.dumps({"points": points if points is not None else []}),
                        encoding="utf-8")
    return path


def _point(n, run_id, perf_index=1.05, decision="accepted", **extra):
    point = {"n": n, "run_id": run_id, "perf_index": perf_index, "decision": decision}
    point.update(extra)
    return point


def _scan(tmp_path, ledger=True):
    if ledger:
        (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    rep = []
    counts = []
    ce.check_bundle_trend_points(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_point_that_matches_its_row_is_clean(tmp_path):
    _row(tmp_path, "033005")
    _bundle(tmp_path, "v001", [_point(1, "033005")])
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 1, 0, 0]


def test_a_perf_index_that_the_row_does_not_hold_warns(tmp_path):
    _row(tmp_path, "033005", perf_index=1.10)
    _bundle(tmp_path, "v001", [_point(1, "033005", perf_index=1.05)])
    rep, counts = _scan(tmp_path)
    assert counts == [1, 1, 0, 1, 0]
    assert len(rep) == 1
    assert "A229-bundle-trend-points" in repr(rep[0])


def test_a_decision_that_the_row_does_not_hold_warns(tmp_path):
    _row(tmp_path, "033005", decision="rejected")
    _bundle(tmp_path, "v001", [_point(1, "033005", decision="accepted")])
    rep, counts = _scan(tmp_path)
    assert counts == [1, 1, 0, 1, 0]
    assert len(rep) == 1


def test_a_cumulative_that_the_row_does_not_hold_warns(tmp_path):
    _row(tmp_path, "033005", cumulative=2.0)
    _bundle(tmp_path, "v001", [_point(1, "033005", cumulative=2.5)])
    rep, counts = _scan(tmp_path)
    assert counts == [1, 1, 0, 1, 0]


def test_a_point_naming_no_ledger_row_warns(tmp_path):
    _bundle(tmp_path, "v001", [_point(1, "999999")])
    rep, counts = _scan(tmp_path)
    assert counts == [1, 1, 0, 0, 1]
    assert len(rep) == 1


def test_the_warning_caps_the_offenders_it_names(tmp_path):
    _bundle(tmp_path, "v001", [_point(i, "99999%d" % i) for i in range(5)])
    rep, _ = _scan(tmp_path)
    assert "..." in repr(rep[0])


def test_a_bundle_with_no_points_makes_no_claim(tmp_path):
    _bundle(tmp_path, "v001", [])
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0, 0]


def test_a_point_without_a_run_id_is_skipped(tmp_path):
    _bundle(tmp_path, "v001", [{"n": 1, "perf_index": 1.05}])
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 0, 0, 0, 0]


def test_a_point_that_is_not_an_object_is_skipped(tmp_path):
    _bundle(tmp_path, "v001", [1, 2, 3])
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 0, 0, 0, 0]


def test_a_trend_payload_that_is_not_an_object_is_skipped(tmp_path):
    _bundle(tmp_path, "v001", payload="[]")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0, 0]


def test_a_broken_trend_file_is_skipped(tmp_path):
    _bundle(tmp_path, "v001", payload="{not json")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0, 0]


def test_each_bundle_is_judged_on_its_own_points(tmp_path):
    _row(tmp_path, "033005")
    _bundle(tmp_path, "v001", [_point(1, "033005")])
    _bundle(tmp_path, "v002", [_point(1, "033005", perf_index=9.9)])
    rep, counts = _scan(tmp_path)
    assert counts == [2, 2, 1, 1, 0]
    assert len(rep) == 1


def test_a_tree_without_a_versions_directory_is_silent(tmp_path):
    _row(tmp_path, "033005")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0, 0]


def test_a_ledger_root_that_is_gone_is_silent(tmp_path):
    _bundle(tmp_path, "v001", [_point(1, "033005")])
    rep, counts = [], [3, 3, 3, 3, 3]
    ce.check_bundle_trend_points(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    assert rep == []
    assert counts == [0, 0, 0, 0, 0]
