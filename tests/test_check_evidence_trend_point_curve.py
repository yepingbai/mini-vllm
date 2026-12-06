"""A207 -- a curve point's ordinal and cumulative must be what the series produces."""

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
    ce.check_trend_point_curve(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


POINTS = [{"run_id": "r1", "n": 1, "cumulative": 1.1},
          {"run_id": "r2", "n": 2, "cumulative": 1.1}]


def test_a_curve_that_closes_is_clean(tmp_path):
    _row(tmp_path, "r1", 1.1, "accepted")
    _row(tmp_path, "r2", 1.0, "rejected")
    _trend(tmp_path, POINTS)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [2, 2, 2, 0]


def test_a_renumbered_point_fires(tmp_path):
    _row(tmp_path, "r1", 1.1, "accepted")
    _row(tmp_path, "r2", 1.0, "rejected")
    _trend(tmp_path, [POINTS[0], {"run_id": "r2", "n": 9, "cumulative": 1.1}])
    rep, counts = _scan(tmp_path)
    assert counts == [2, 2, 2, 1]
    assert rep[0]["check"] == "A207-trend-curve"
    assert rep[0]["level"] == "WARN"
    assert "'r2' is 2 on the curve but prints n=9" in rep[0]["msg"]


def test_a_transplanted_cumulative_fires(tmp_path):
    _row(tmp_path, "r1", 1.1, "accepted")
    _row(tmp_path, "r2", 1.0, "rejected")
    _trend(tmp_path, [POINTS[0], {"run_id": "r2", "n": 2, "cumulative": 1.2}])
    rep, counts = _scan(tmp_path)
    assert counts == [2, 2, 2, 1]
    assert "prints cumulative=1.2 but the accepted rows up to it multiply to 1.100000000000" in rep[0]["msg"]


def test_an_accepted_row_multiplies_into_the_curve(tmp_path):
    _row(tmp_path, "r1", 1.1, "accepted")
    _row(tmp_path, "r2", 1.2, "accepted")
    _trend(tmp_path, [POINTS[0], {"run_id": "r2", "n": 2, "cumulative": 1.32}])
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [2, 2, 2, 0]


def test_a_rejected_row_does_not_multiply(tmp_path):
    _row(tmp_path, "r1", 1.1, "accepted")
    _row(tmp_path, "r2", 1.5, "rejected")
    _trend(tmp_path, [POINTS[0], {"run_id": "r2", "n": 2, "cumulative": 1.1}])
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [2, 2, 2, 0]


def test_a_point_without_an_ordinal_still_checks_its_cumulative(tmp_path):
    _row(tmp_path, "r1", 1.1, "accepted")
    _trend(tmp_path, [{"run_id": "r1", "cumulative": 2.2}])
    rep, counts = _scan(tmp_path)
    assert counts == [1, 0, 1, 1]
    assert "cumulative=2.2" in rep[0]["msg"]


def test_a_point_without_a_cumulative_still_checks_its_ordinal(tmp_path):
    _row(tmp_path, "r1", 1.1, "accepted")
    _trend(tmp_path, [{"run_id": "r1", "n": 5}])
    rep, counts = _scan(tmp_path)
    assert counts == [1, 1, 0, 1]
    assert "prints n=5" in rep[0]["msg"]


def test_boolean_cumulative_is_not_a_number(tmp_path):
    _row(tmp_path, "r1", 1.1, "accepted")
    _trend(tmp_path, [{"run_id": "r1", "n": 1, "cumulative": True}])
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 0, 0]


def test_a_trend_without_points_is_not_a_claim(tmp_path):
    _trend(tmp_path, {"this_version_perf_index": 1.0})
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_unreadable_trend_is_skipped(tmp_path):
    _trend(tmp_path, "{not json")
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_missing_versions_directory_is_quiet(tmp_path):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True)
    rep = []
    counts = []
    ce.check_trend_point_curve(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_message_names_the_snapshot_and_the_point(tmp_path):
    _row(tmp_path, "r1", 1.1, "accepted")
    _trend(tmp_path, [{"run_id": "r1", "n": 1, "cumulative": 9.9}], name="v007")
    rep, counts = _scan(tmp_path)
    assert "versions/v007" in rep[0]["msg"]
    assert "'r1' prints cumulative=9.9" in rep[0]["msg"]
    assert rep[0]["path"].endswith(os.path.join("v007", "trend.json"))
