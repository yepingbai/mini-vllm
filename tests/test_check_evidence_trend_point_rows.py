"""A206 -- every point on a snapshot's trend curve must be the row it names."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _row(tmp_path, run_id, index, decision):
    led = tmp_path / "benchmarks" / "ledger"
    led.mkdir(parents=True, exist_ok=True)
    (led / (run_id + ".json")).write_text(
        json.dumps({"run_id": run_id, "perf_index": index, "decision": decision}),
        encoding="utf-8")


def _trend(tmp_path, points, name="v001"):
    vdir = tmp_path / "benchmarks" / "results" / "versions" / name
    vdir.mkdir(parents=True, exist_ok=True)
    (vdir / "trend.json").write_text(
        points if isinstance(points, str) else json.dumps({"points": points}),
        encoding="utf-8")


def _scan(tmp_path):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    rep = []
    counts = []
    ce.check_trend_point_rows(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


POINTS = [{"run_id": "141001-r2", "perf_index": 1.0, "decision": "rejected"},
          {"run_id": "140001-r3", "perf_index": 0.99, "decision": "rejected"}]


def test_points_that_name_their_rows_are_clean(tmp_path):
    _row(tmp_path, "141001-r2", 1.0, "rejected")
    _row(tmp_path, "140001-r3", 0.99, "rejected")
    _trend(tmp_path, POINTS)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [2, 2, 0, 0]


def test_a_point_with_another_index_fires(tmp_path):
    _row(tmp_path, "141001-r2", 1.0, "rejected")
    _row(tmp_path, "140001-r3", 1.05, "rejected")
    _trend(tmp_path, POINTS)
    rep, counts = _scan(tmp_path)
    assert counts == [2, 2, 1, 0]
    assert rep[0]["check"] == "A206-trend-point-row"
    assert rep[0]["level"] == "WARN"
    assert "point 140001-r3 prints perf_index=0.99, the row states 1.05" in rep[0]["msg"]


def test_a_point_with_another_decision_fires(tmp_path):
    _row(tmp_path, "141001-r2", 1.0, "accepted")
    _row(tmp_path, "140001-r3", 0.99, "rejected")
    _trend(tmp_path, POINTS)
    rep, counts = _scan(tmp_path)
    assert counts == [2, 2, 1, 0]
    assert "prints decision 'rejected', the row states 'accepted'" in rep[0]["msg"]


def test_a_point_naming_no_row_fires(tmp_path):
    _row(tmp_path, "141001-r2", 1.0, "rejected")
    _trend(tmp_path, POINTS)
    rep, counts = _scan(tmp_path)
    assert counts == [2, 1, 0, 1]
    assert "point 140001-r3 names a cycle no ledger row records" in rep[0]["msg"]


def test_a_non_string_run_id_is_skipped(tmp_path):
    _trend(tmp_path, [{"run_id": 7, "perf_index": 3.0}])
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_non_numeric_index_still_checks_the_decision(tmp_path):
    _row(tmp_path, "141001-r2", 1.0, "rejected")
    _trend(tmp_path, [{"run_id": "141001-r2", "perf_index": "x", "decision": "rejected"}])
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 0, 0]


def test_rounding_in_the_last_place_is_not_drift(tmp_path):
    _row(tmp_path, "141001-r2", 1.0, "rejected")
    _trend(tmp_path, [{"run_id": "141001-r2", "perf_index": 1.0000000001,
                       "decision": "rejected"}])
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 0, 0]


def test_a_trend_without_points_is_not_a_claim(tmp_path):
    _row(tmp_path, "141001-r2", 1.0, "rejected")
    _trend(tmp_path, {"this_version_perf_index": 1.0})
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_unreadable_trend_is_skipped(tmp_path):
    _trend(tmp_path, "{not json")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_non_object_trend_is_skipped(tmp_path):
    _trend(tmp_path, json.dumps([1, 2, 3]))
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_missing_versions_directory_is_quiet(tmp_path):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True)
    rep = []
    counts = []
    ce.check_trend_point_rows(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_message_names_the_snapshot_and_the_point(tmp_path):
    _row(tmp_path, "141001-r2", 1.0, "rejected")
    _trend(tmp_path, [{"run_id": "141001-r2", "perf_index": 0.5, "decision": "rejected"}],
           name="v007")
    rep, counts = _scan(tmp_path)
    assert "versions/v007" in rep[0]["msg"]
    assert "point 141001-r2 prints perf_index=0.5, the row states 1.0" in rep[0]["msg"]
    assert rep[0]["path"].endswith(os.path.join("v007", "trend.json"))
