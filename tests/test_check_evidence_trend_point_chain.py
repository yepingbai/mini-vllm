"""A182: a version's trend.json curve must be the chain it draws."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _point(n, decision="rejected", perf=1.0, cumulative=1.0, run_id="000001"):
    return {"n": n, "run_id": run_id, "decision": decision,
            "perf_index": perf, "cumulative": cumulative}


def _curve():
    return {"points": [
        _point(1, "accepted", 1.05, 1.05, "001001"),
        _point(2, "rejected", 1.0, 1.05, "002002"),
        _point(3, "inconclusive", 1.02, 1.05, "003003"),
        _point(4, "accepted", 1.0, 1.05, "004004"),
    ]}


def _repo(tmp_path, curve=None, raw=None):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    vdir = repo / "benchmarks" / "results" / "versions" / "v001"
    vdir.mkdir(parents=True)
    text = raw if raw is not None else json.dumps(curve if curve is not None else _curve())
    (vdir / "trend.json").write_text(text, encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_trend_point_chain(
        rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_faithful_curve_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 8, 0]


def test_a_skipped_point_number_is_reported(tmp_path):
    curve = _curve()
    curve["points"][2]["n"] = 9
    rep, counts = _scan(_repo(tmp_path, curve))
    assert len(rep) == 1
    assert "A182-trend-point-chain" in rep[0]["check"]
    assert "point 3 states n=9" in rep[0]["msg"]
    assert counts == [1, 8, 1]


def test_a_cumulative_no_product_produces_is_reported(tmp_path):
    curve = _curve()
    curve["points"][1]["cumulative"] = 1.2
    rep, counts = _scan(_repo(tmp_path, curve))
    assert len(rep) == 1
    assert "point 2 (002002) states cumulative 1.2" in rep[0]["msg"]
    assert counts == [1, 8, 1]


def test_a_rejected_point_does_not_move_the_chain(tmp_path):
    curve = _curve()
    curve["points"][1]["cumulative"] = 1.1025
    rep, _ = _scan(_repo(tmp_path, curve))
    assert len(rep) == 1
    assert "point 2" in rep[0]["msg"]


def test_an_accepted_point_moves_the_chain(tmp_path):
    curve = _curve()
    curve["points"][3]["cumulative"] = 1.1025
    rep, _ = _scan(_repo(tmp_path, curve))
    assert len(rep) == 1
    assert "point 4" in rep[0]["msg"]


def test_a_two_move_drift_is_counted_twice(tmp_path):
    curve = _curve()
    curve["points"][1]["cumulative"] = 1.2
    curve["points"][2]["cumulative"] = 1.3
    rep, counts = _scan(_repo(tmp_path, curve))
    assert len(rep) == 1
    assert counts == [1, 8, 2]


def test_the_curve_path_is_reported(tmp_path):
    curve = _curve()
    curve["points"][0]["n"] = 7
    rep, _ = _scan(_repo(tmp_path, curve))
    assert rep[0]["path"].endswith("v001/trend.json")
    assert rep[0]["line"]


def test_a_curve_without_points_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"points": "none"}))
    assert rep == []
    assert counts == [0, 0, 0]


def test_an_unparseable_curve_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, raw="{"))
    assert rep == []
    assert counts == [0, 0, 0]


def test_a_point_without_a_cumulative_is_still_positioned(tmp_path):
    curve = _curve()
    del curve["points"][1]["cumulative"]
    rep, counts = _scan(_repo(tmp_path, curve))
    assert rep == []
    assert counts == [1, 7, 0]


def test_a_boolean_cumulative_is_ignored(tmp_path):
    curve = _curve()
    curve["points"][1]["cumulative"] = True
    rep, counts = _scan(_repo(tmp_path, curve))
    assert rep == []
    assert counts == [1, 7, 0]


def test_several_curves_are_counted(tmp_path):
    repo = _repo(tmp_path)
    other = repo / "benchmarks" / "results" / "versions" / "v002"
    other.mkdir(parents=True)
    curve = _curve()
    curve["points"][0]["n"] = 2
    (other / "trend.json").write_text(json.dumps(curve), encoding="utf-8")
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert counts == [2, 16, 1]
