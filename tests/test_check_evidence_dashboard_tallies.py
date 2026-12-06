"""A91: the dashboard's totals must be the archive's tallies."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

ROWS = [
    {"run_id": "001", "created_at": "2026-11-30T00:55:53+0800", "decision": "accepted",
     "perf_index": 1.1, "cumulative": 1.1},
    {"run_id": "002", "created_at": "2026-11-30T01:17:36+0800", "decision": "inconclusive",
     "perf_index": 1.0, "cumulative": 1.1},
    {"run_id": "003", "created_at": "2026-11-30T02:17:36+0800", "decision": "rejected",
     "perf_index": 1.0, "cumulative": 1.1},
]

INDEX = {"schema_version": 1, "count": 1, "latest": "v001",
         "versions": [{"version": "v001", "run_id": "001", "cumulative": 1.1}]}


def _dash(cycles=None, accepted=1, versions=None, cumulative=1.1, latest="v001",
          run_ids=None):
    ids = run_ids if run_ids is not None else [r["run_id"] for r in ROWS]
    cyc = cycles if cycles is not None else [
        {"n": i + 1, "run_id": rid, "decision": r["decision"]}
        for i, (rid, r) in enumerate(zip(ids, ROWS))]
    vers = versions if versions is not None else [
        {"version": "v001", "run_id": "001", "cumulative": 1.1}]
    return {"generated_at": "2026-12-04T17:47:57+0800",
            "summary": {"cycles": len(ids), "accepted": accepted,
                        "cumulative": cumulative},
            "cycles": cyc, "versions": vers, "latest": latest}


def _repo(tmp_path, dash=None, index=None, rows=None):
    repo = tmp_path / "repo"
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    for row in (ROWS if rows is None else rows):
        (ledger / (row["run_id"] + ".json")).write_text(json.dumps(row), encoding="utf-8")
    (repo / "benchmarks" / "results" / "dashboard").mkdir(parents=True, exist_ok=True)
    (repo / "benchmarks" / "results" / "versions").mkdir(parents=True, exist_ok=True)
    (repo / ce.A91_DASH).write_text(
        json.dumps(_dash() if dash is None else dash), encoding="utf-8")
    (repo / ce.A91_INDEX).write_text(
        json.dumps(INDEX if index is None else index), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_dashboard_tallies(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_dashboard_that_tallies_the_ledger_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts[0] == 3 and counts[1] == 9 and counts[2] == 0


def test_a_stale_cycle_count_is_flagged(tmp_path):
    dash = _dash()
    dash["summary"]["cycles"] = 4
    rep, counts = _scan(_repo(tmp_path, dash=dash))
    assert len(rep) == 1
    assert rep[0]["check"] == "A91-dashboard-tally-drift"
    assert "summary.cycles" in rep[0]["msg"]


def test_a_stale_accepted_count_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, dash=_dash(accepted=2)))
    assert len(rep) == 1 and "summary.accepted" in rep[0]["msg"]


def test_a_stale_cumulative_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, dash=_dash(cumulative=1.5)))
    assert len(rep) == 1 and counts[2] == 1


def test_a_stale_latest_version_is_flagged(tmp_path):
    dash = _dash()
    dash["versions"][0]["version"] = "v009"
    rep, counts = _scan(_repo(tmp_path, dash=dash))
    assert len(rep) == 1 and "latest version id" in rep[0]["msg"]


def test_a_cycle_missing_from_the_dashboard_is_flagged(tmp_path):
    dash = _dash()
    dash["cycles"] = dash["cycles"][:2]
    rep, counts = _scan(_repo(tmp_path, dash=dash))
    assert rep and any("unlisted" in r["msg"] for r in rep)


def test_an_extra_version_is_flagged(tmp_path):
    dash = _dash()
    dash["versions"].append({"version": "v002", "run_id": "999", "cumulative": 1.2})
    rep, counts = _scan(_repo(tmp_path, dash=dash))
    assert rep and any("extra" in r["msg"] for r in rep)


def test_an_unreadable_dashboard_is_advisory(tmp_path):
    repo = _repo(tmp_path)
    (repo / ce.A91_DASH).write_text("{not json", encoding="utf-8")
    rep, counts = _scan(repo)
    assert len(rep) == 1
    assert rep[0]["check"] == "A91-dashboard-unreadable"
