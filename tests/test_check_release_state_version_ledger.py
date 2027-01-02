"""Each version bundle must freeze the ledger row it was cut from.

Measured: 11 bundles, 11 single-object snapshots, every one equal to its own
archive row on the seven provenance fields, each under a manifest naming the same
run, the snapshots covering exactly the accepted cycles in archive order.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402

ROWS = (
    {"run_id": "010008", "created_at": "2026-11-30T01:17:36+0800",
     "branch": "bench-dev-improved-010008-agent1", "proposal_id": "p-010008",
     "agent": "agent1", "decision": "accepted", "perf_index": 1.125},
    {"run_id": "011820", "created_at": "2026-11-30T01:41:24+0800",
     "branch": "bench-dev-improved-011820-agent1", "proposal_id": "p-011820",
     "agent": "agent1", "decision": "accepted", "perf_index": 1.0625},
    {"run_id": "015004", "created_at": "2026-11-30T02:09:02+0800",
     "branch": "bench-dev-improved-015004-agent1", "proposal_id": "p-015004",
     "agent": "agent1", "decision": "rejected", "perf_index": 0.98},
)
BUNDLES = (("v001", "010008"), ("v002", "011820"))


def _row(run_id, rows=ROWS):
    for row in rows:
        if row["run_id"] == run_id:
            return dict(row)
    return {"run_id": run_id}


def _bundle(root, name, run_id, snap=None, text=None, manifest_run=None, rows=ROWS):
    base = Path(root) / "benchmarks" / "results" / "versions" / name
    base.mkdir(parents=True, exist_ok=True)
    (base / "manifest.json").write_text(json.dumps(
        {"version": name, "run_id": manifest_run if manifest_run is not None else run_id}))
    body = _row(run_id, rows) if snap is None else snap
    # The real file is a pretty-printed object, not one JSON per line.
    payload = json.dumps(body, indent=2) if text is None else text
    (base / "ledger.jsonl").write_text(payload if payload.endswith("\n")
                                       else payload + "\n")


def _tree(root, rows=ROWS, bundles=BUNDLES):
    ledger = Path(root) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    for row in rows:
        (ledger / f"{row['run_id']}.json").write_text(json.dumps(row, indent=1))
    for name, run_id in bundles:
        _bundle(root, name, run_id, rows=rows)


def test_the_intact_bundles_freeze_their_own_rows(tmp_path):
    _tree(tmp_path)
    assert crs._version_ledger_snapshot_unbound(tmp_path) == []


def test_a_tree_without_version_bundles_is_not_judged(tmp_path):
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "010008.json").write_text(json.dumps(ROWS[0]))
    assert crs._version_ledger_snapshot_unbound(tmp_path) == []


def test_an_unparseable_snapshot_is_a_problem(tmp_path):
    _tree(tmp_path)
    _bundle(tmp_path, "v001", "010008", text="{oops\n")
    bad = crs._version_ledger_snapshot_unbound(tmp_path)
    assert any("not one JSON object" in msg for msg in bad), bad


def test_a_snapshot_that_is_not_an_object_is_a_problem(tmp_path):
    _tree(tmp_path)
    _bundle(tmp_path, "v001", "010008", text=json.dumps([1, 2]) + "\n")
    bad = crs._version_ledger_snapshot_unbound(tmp_path)
    assert any("not an object" in msg for msg in bad), bad


def test_a_snapshot_holding_two_records_is_a_problem(tmp_path):
    _tree(tmp_path)
    two = json.dumps(_row("010008"), indent=2) + "\n" + json.dumps(_row("011820"), indent=2)
    _bundle(tmp_path, "v001", "010008", text=two + "\n")
    bad = crs._version_ledger_snapshot_unbound(tmp_path)
    assert any("more than one record" in msg for msg in bad), bad


def test_a_snapshot_naming_no_run_is_a_problem(tmp_path):
    _tree(tmp_path)
    _bundle(tmp_path, "v001", "010008", snap={"decision": "accepted"})
    bad = crs._version_ledger_snapshot_unbound(tmp_path)
    assert any("names no run" in msg for msg in bad), bad


def test_two_bundles_freezing_one_run_is_a_problem(tmp_path):
    _tree(tmp_path)
    _bundle(tmp_path, "v002", "010008")
    bad = crs._version_ledger_snapshot_unbound(tmp_path)
    assert any("repeats run 010008" in msg for msg in bad), bad


def test_a_snapshot_of_a_run_the_archive_lacks_is_a_problem(tmp_path):
    _tree(tmp_path)
    _bundle(tmp_path, "v001", "010008", snap={"run_id": "999999"})
    bad = crs._version_ledger_snapshot_unbound(tmp_path)
    assert any("does not hold" in msg for msg in bad), bad


def test_a_snapshot_stating_another_decision_is_a_problem(tmp_path):
    _tree(tmp_path)
    snap = _row("011820")
    snap["decision"] = "rejected"
    _bundle(tmp_path, "v002", "011820", snap=snap)
    bad = crs._version_ledger_snapshot_unbound(tmp_path)
    assert any("states decision 'rejected'" in msg for msg in bad), bad


def test_a_snapshot_stating_another_branch_is_a_problem(tmp_path):
    _tree(tmp_path)
    snap = _row("010008")
    snap["branch"] = "bench-dev-improved-999999-agent1"
    _bundle(tmp_path, "v001", "010008", snap=snap)
    bad = crs._version_ledger_snapshot_unbound(tmp_path)
    assert any("states branch" in msg for msg in bad), bad


def test_a_snapshot_stating_another_perf_index_is_a_problem(tmp_path):
    _tree(tmp_path)
    snap = _row("011820")
    snap["perf_index"] = 1.0995
    _bundle(tmp_path, "v002", "011820", snap=snap)
    bad = crs._version_ledger_snapshot_unbound(tmp_path)
    assert any("states perf_index" in msg for msg in bad), bad


def test_a_perf_index_within_the_tolerance_is_not_a_problem(tmp_path):
    _tree(tmp_path)
    snap = _row("011820")
    snap["perf_index"] = 1.0625 + 1e-12
    _bundle(tmp_path, "v002", "011820", snap=snap)
    assert crs._version_ledger_snapshot_unbound(tmp_path) == []


def test_bundles_wound_back_in_time_are_a_problem(tmp_path):
    _tree(tmp_path, bundles=(("v001", "011820"), ("v002", "010008")))
    bad = crs._version_ledger_snapshot_unbound(tmp_path)
    assert any("cut before" in msg for msg in bad), bad


def test_a_snapshot_under_another_manifest_run_is_a_problem(tmp_path):
    _tree(tmp_path)
    _bundle(tmp_path, "v002", "011820", manifest_run="010008")
    bad = crs._version_ledger_snapshot_unbound(tmp_path)
    assert any("under a manifest for '010008'" in msg for msg in bad), bad
