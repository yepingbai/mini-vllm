"""A26: the board's directory listing must be a projection of the ledger.

``ledger-index.json`` is what the live page fetches over http before reading a
single row: ``runs`` decides which ledgers it fetches at all.  ``make_live_cycles.py``
writes ``count`` and ``runs`` from the same model that builds the page, and no arm
re-read them, so an index left behind by a failed publish silently drops rows from
the page or claims cycles that are not on disk.

A26 binds ``count`` to the ledger row count, each ``runs[i]`` to the writer's
``(created_at, run_id)`` order, and ``gate`` to the archived bar.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import check_evidence as ce  # noqa: E402


def _entry(run_id, created_at):
    return {"run_id": run_id, "created_at": created_at, "decision": "rejected",
            "perf_index": 1.0}


def _tree(tmp_path, index=None, raw=None) -> Path:
    root = tmp_path / "benchmarks"
    (root / "ledger").mkdir(parents=True, exist_ok=True)
    rows = [_entry("900001", "2026-12-03T00:55:53+0800"),
            _entry("900002", "2026-12-03T01:00:00+0800")]
    for row in rows:
        (root / "ledger" / f"{row['run_id']}.json").write_text(json.dumps(row))
    dash = root / "results" / "dashboard"
    dash.mkdir(parents=True, exist_ok=True)
    if index is None:
        index = {"generated_at": "2026-12-03T02:00:00+0800", "gate": 1.03,
                 "count": 2, "runs": ["900001", "900002"]}
    (dash / "ledger-index.json").write_text(raw if raw is not None else json.dumps(index))
    return root


def _scan(tree: Path):
    rep, counts = [], []
    ce.check_ledger_index(rep, [str(tree)], counts)
    return rep, counts


def test_an_index_projected_from_the_ledger_is_bound(tmp_path):
    rep, counts = _scan(_tree(tmp_path))

    assert rep == []
    assert counts[0] == 1
    assert counts[1] == counts[2] == 4
    assert counts[3] == 0


def test_a_dropped_run_id_is_named_with_its_slot(tmp_path):
    index = {"gate": 1.03, "count": 2, "runs": ["900001"]}

    rep, _ = _scan(_tree(tmp_path, index=index))

    assert len(rep) == 1
    assert rep[0]["check"] == "A26-ledger-index-drift"
    assert "runs[1]" in rep[0]["msg"] and "900002" in rep[0]["msg"]
    assert "index lists 1 run_id(s) for 2 ledger row(s)" in rep[0]["msg"]


def test_a_reordered_listing_is_a_drift(tmp_path):
    index = {"gate": 1.03, "count": 2, "runs": ["900002", "900001"]}

    rep, _ = _scan(_tree(tmp_path, index=index))

    assert len(rep) == 1
    assert "runs[0]" in rep[0]["msg"]


def test_a_stale_count_is_a_drift(tmp_path):
    index = {"gate": 1.03, "count": 3, "runs": ["900001", "900002"]}

    rep, _ = _scan(_tree(tmp_path, index=index))

    assert len(rep) == 1
    assert "count: index claims 3" in rep[0]["msg"]


def test_a_stale_gate_bar_is_a_drift(tmp_path):
    index = {"gate": 1.05, "count": 2, "runs": ["900001", "900002"]}

    rep, _ = _scan(_tree(tmp_path, index=index))

    assert len(rep) == 1
    assert "gate: index claims 1.05" in rep[0]["msg"]


def test_an_index_without_runs_is_unreadable(tmp_path):
    rep, counts = _scan(_tree(tmp_path, index={"gate": 1.03, "count": 2}))

    assert len(rep) == 1
    assert rep[0]["check"] == "A26-ledger-index-unreadable"
    assert "NoneType" in rep[0]["msg"] and "run_id list" in rep[0]["msg"]
    assert counts == [1, 0, 0, 1]


def test_a_truncated_index_is_unreadable_not_absent(tmp_path):
    rep, counts = _scan(_tree(tmp_path, raw='{"gate": 1.03, "count": 2, "runs": ["9000'))

    assert len(rep) == 1
    assert rep[0]["check"] == "A26-ledger-index-unreadable"
    assert "not readable JSON" in rep[0]["msg"]
    assert counts == [0, 0, 0, 1]


def test_a_listing_that_is_not_an_object_is_unreadable(tmp_path):
    rep, counts = _scan(_tree(tmp_path, index=["900001", "900002"]))

    assert len(rep) == 1
    assert rep[0]["check"] == "A26-ledger-index-unreadable"
    assert "list" in rep[0]["msg"] and "listing object" in rep[0]["msg"]
    assert counts == [0, 0, 0, 1]
