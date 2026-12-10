"""A24: the board's frozen-version inventory must be a projection of the bundles.

``dashboard.json`` carries a ``versions[]`` list -- the release's own inventory
of frozen snapshots -- and a ``summary`` of the latest measured cycle.  A22 binds
the per-cycle series and three summary numbers, deliberately leaving
``versions[]`` alone (it forced the order question), so a dropped version, a
version row still naming an older candidate, or a "latest" pointing at a cycle
the board does not show all read as a coherent page.

A24 requires one row per ``versions/vNNN/manifest.json``, matched by name, and
compares ``run_id``, ``created_at``, ``perf_index``, ``cumulative`` and
``candidate_sha`` with that manifest.  ``summary.latest_cycle``,
``latest_perf_index`` and the latest ``b1``/``b8``/``prefill_ms`` bind to the
last ``cycles[]`` row that measured any case, which is what
``make_dashboard.latest_measured`` selects.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import check_evidence as ce  # noqa: E402


def _manifest(version="v001", run_id="900001", candidate_sha="abcdef12"):
    return {
        "version": version,
        "run_id": run_id,
        "created_at": "2026-12-03T00:55:53+0800",
        "perf_index": 1.0969167441521719,
        "cumulative": 1.0969167441521719,
        "candidate_sha": candidate_sha,
        "cases": {"decode_b1": {"candidate": 15.936}},
    }


def _row(manifest, **over):
    row = {"version": manifest["version"], "run_id": manifest["run_id"],
           "created_at": manifest["created_at"],
           "perf_index": manifest["perf_index"],
           "cumulative": manifest["cumulative"],
           "candidate_sha": manifest["candidate_sha"]}
    row.update(over)
    return row


def _cycle(n=1, run_id="900001", b1=15.936, b8=78.764, prefill=901.63):
    return {"n": n, "run_id": run_id, "created_at": "2026-12-03T00:55:53+0800",
            "decision": "accepted", "perf_index": 1.0969, "cumulative": 1.0969,
            "b1": b1, "b8": b8, "prefill_ms": prefill, "perf_ok": True}


def _summary(**over):
    s = {"cycles": 1, "accepted": 1, "cumulative": 1.0969167441521719,
         "latest_perf_index": 1.0969, "latest_cycle": "900001",
         "b1": 15.936, "b8": 78.764, "prefill_ms": 901.63}
    s.update(over)
    return s


def _tree(tmp_path, versions=None, summary=None, cycles=None) -> Path:
    root = tmp_path / "benchmarks"
    (root / "ledger").mkdir(parents=True, exist_ok=True)
    (root / "ledger" / "900001.json").write_text(json.dumps({"run_id": "900001"}))
    versions = versions if versions is not None else [_manifest()]
    vroot = root / "results" / "versions"
    for manifest in versions:
        (vroot / manifest["version"]).mkdir(parents=True, exist_ok=True)
        (vroot / manifest["version"] / "manifest.json").write_text(json.dumps(manifest))
    board = {
        "summary": _summary() if summary is None else summary,
        "cycles": [_cycle()] if cycles is None else cycles,
        "versions": [_row(m) for m in versions],
    }
    dash = root / "results" / "dashboard"
    dash.mkdir(parents=True, exist_ok=True)
    (dash / "dashboard.json").write_text(json.dumps(board))
    return root


def _scan(tree: Path):
    rep, counts = [], []
    ce.check_dashboard_versions(rep, [str(tree)], counts)
    return rep, counts


def test_an_inventory_projected_from_the_bundles_is_bound(tmp_path):
    rep, counts = _scan(_tree(tmp_path))

    assert rep == []
    assert counts[0] == 1
    assert counts[1] == counts[2] == 10
    assert counts[3] == 0


def test_a_dropped_version_is_named(tmp_path):
    first, second = _manifest("v001"), _manifest("v002", run_id="900002")
    tree = _tree(tmp_path, versions=[first, second])
    board = json.loads((tree / "results" / "dashboard" / "dashboard.json").read_text())
    board["versions"] = [_row(first)]
    (tree / "results" / "dashboard" / "dashboard.json").write_text(json.dumps(board))

    rep, _ = _scan(tree)

    assert len(rep) == 1
    assert rep[0]["check"] == "A24-dashboard-versions-drift"
    assert "omits frozen bundle" in rep[0]["msg"] and "v002" in rep[0]["msg"]


def test_a_version_row_naming_another_candidate_is_a_drift(tmp_path):
    manifest = _manifest()
    tree = _tree(tmp_path)
    board = json.loads((tree / "results" / "dashboard" / "dashboard.json").read_text())
    board["versions"] = [_row(manifest, candidate_sha="deadbeef")]
    (tree / "results" / "dashboard" / "dashboard.json").write_text(json.dumps(board))

    rep, _ = _scan(tree)

    assert len(rep) == 1
    assert "candidate_sha" in rep[0]["msg"]
    assert "deadbeef" in rep[0]["msg"] and "abcdef12" in rep[0]["msg"]


def test_a_version_row_naming_another_run_is_a_drift(tmp_path):
    manifest = _manifest()
    tree = _tree(tmp_path)
    board = json.loads((tree / "results" / "dashboard" / "dashboard.json").read_text())
    board["versions"] = [_row(manifest, run_id="900999")]
    (tree / "results" / "dashboard" / "dashboard.json").write_text(json.dumps(board))

    rep, _ = _scan(tree)

    assert len(rep) == 1
    assert "v001.run_id" in rep[0]["msg"]


def test_a_version_with_no_bundle_on_disk_is_a_drift(tmp_path):
    tree = _tree(tmp_path)
    board = json.loads((tree / "results" / "dashboard" / "dashboard.json").read_text())
    board["versions"].append(_row(_manifest("v777", run_id="900777")))
    (tree / "results" / "dashboard" / "dashboard.json").write_text(json.dumps(board))

    rep, _ = _scan(tree)

    assert len(rep) == 1
    assert "no frozen bundle on disk" in rep[0]["msg"] and "v777" in rep[0]["msg"]


def test_summary_latest_binds_to_the_last_measured_row_not_the_last_row(tmp_path):
    rows = [
        _cycle(n=1),
        _cycle(n=2, run_id="900002"),
        {"n": 3, "run_id": "900003", "created_at": "2026-12-03T01:00:00+0800",
         "decision": "rejected", "perf_index": 1.0, "cumulative": 1.0969,
         "b1": None, "b8": None, "prefill_ms": None, "perf_ok": False},
    ]
    tree = _tree(tmp_path, cycles=rows,
                 summary=_summary(latest_cycle="900002", latest_perf_index=1.0969))

    rep, _ = _scan(tree)

    # The trailing no_gate row measured nothing, so "latest" is the second row;
    # binding it to the last row would fire on a correct board.
    assert rep == []


def test_a_stale_latest_cycle_is_a_drift(tmp_path):
    tree = _tree(tmp_path, summary=_summary(latest_cycle="900003"))

    rep, _ = _scan(tree)

    assert len(rep) == 1
    assert "summary.latest_cycle" in rep[0]["msg"]


def test_a_stale_latest_b1_is_a_drift(tmp_path):
    tree = _tree(tmp_path, summary=_summary(b1=16.44))

    rep, _ = _scan(tree)

    assert len(rep) == 1
    assert "summary.b1" in rep[0]["msg"]
    assert "16.44" in rep[0]["msg"] and "15.936" in rep[0]["msg"]


def test_no_board_on_disk_is_not_counted(tmp_path):
    tree = _tree(tmp_path)
    (tree / "results" / "dashboard" / "dashboard.json").unlink()

    rep, counts = _scan(tree)

    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_summary_latest_follows_the_newest_accepted_row(tmp_path):
    """Cycle 055559: A24 re-derived "the newest measured row" with the writer's
    old rule, so it agreed with a board whose headline was a rejected run."""
    rows = [
        {"n": 1, "run_id": "900000", "created_at": "2026-12-03T00:00:00+0800",
         "decision": "rejected", "perf_index": 1.1, "cumulative": 1.0,
         "b1": 5.5, "b8": 30.0, "prefill_ms": 1400.0, "perf_ok": True},
        {"n": 2, "run_id": "900001", "created_at": "2026-12-03T00:55:53+0800",
         "decision": "accepted", "perf_index": 1.0969, "cumulative": 1.0969,
         "b1": 15.936, "b8": 78.764, "prefill_ms": 901.63, "perf_ok": True},
        {"n": 3, "run_id": "900002", "created_at": "2026-12-03T01:10:00+0800",
         "decision": "rejected", "perf_index": 0.9888, "cumulative": 1.0969,
         "b1": 16.44, "b8": 82.38, "prefill_ms": 901.73, "perf_ok": False},
    ]
    good = _tree(tmp_path / "good", cycles=rows)
    rep, counts = _scan(good)
    assert rep == []
    assert counts[0] == 1 and counts[1] == counts[2] > 0

    bad = _tree(tmp_path / "bad", cycles=rows,
                summary=_summary(latest_cycle="900002", latest_perf_index=0.9888,
                                 b1=16.44, b8=82.38, prefill_ms=901.73))
    rep, _ = _scan(bad)
    assert [r["check"] for r in rep] == ["A24-dashboard-versions-drift"]
    assert "900002" in rep[0]["msg"]
