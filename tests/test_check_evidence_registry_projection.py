"""A45: every row of the committed gate registry must be a ledger row."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

ROWS = [
    {"run_id": "100001", "decision": "rejected", "created_at": "2026-12-01T00:00:00+0800"},
    {"run_id": "100002", "decision": "accepted", "created_at": "2026-12-01T00:10:00+0800"},
]


def _repo(tmp_path, entries=None, rows=None):
    base = tmp_path / "repo" / "benchmarks"
    ledger = base / "ledger"
    ledger.mkdir(parents=True)
    rows = ROWS if rows is None else rows
    for row in rows:
        (ledger / f"{row['run_id']}.json").write_text(json.dumps(row))
    (base / "results" / "gates" / "x").mkdir(parents=True)
    if entries is None:
        entries = [{"run_id": r["run_id"], "decision": r["decision"],
                    "created_at": r["created_at"]} for r in rows]
    (base / "results" / "gate_registry.json").write_text(json.dumps({"entries": entries}))
    return base


def _scan(base):
    rep, counts = [], []
    ce.check_registry_projection(rep, [str(base / "results" / "gates" / "x")], counts)
    return rep, counts


def test_a_registry_that_projects_its_rows_passes(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 8, 8, 0]


def test_an_entry_whose_decision_moved_is_caught(tmp_path):
    base = _repo(tmp_path)
    entries = [{"run_id": "100001", "decision": "accepted",
                "created_at": "2026-12-01T00:00:00+0800"}]
    base.joinpath("results", "gate_registry.json").write_text(json.dumps(
        {"entries": [dict(entries[0]), {"run_id": "100002", "decision": "accepted",
                                        "created_at": "2026-12-01T00:10:00+0800"}]}))
    rep, counts = _scan(base)
    assert [r["check"] for r in rep] == ["A45-registry-projection-drift"]
    assert "decision" in rep[0]["msg"] and counts == [1, 8, 7, 0]


def test_a_row_the_registry_dropped_is_caught(tmp_path):
    base = _repo(tmp_path, entries=[{"run_id": "100001", "decision": "rejected",
                                     "created_at": "2026-12-01T00:00:00+0800"}])
    rep, _ = _scan(base)
    assert [r["check"] for r in rep] == ["A45-registry-projection-drift"]
    assert "missing from the registry" in rep[0]["msg"]


def test_a_row_listed_twice_is_caught(tmp_path):
    base = _repo(tmp_path)
    entry = {"run_id": "100001", "decision": "rejected",
             "created_at": "2026-12-01T00:00:00+0800"}
    base.joinpath("results", "gate_registry.json").write_text(json.dumps(
        {"entries": [dict(entry), dict(entry), {"run_id": "100002", "decision": "accepted",
                                                "created_at": "2026-12-01T00:10:00+0800"}]}))
    rep, _ = _scan(base)
    assert [r["check"] for r in rep] == ["A45-registry-projection-drift"]
    assert "more than once" in rep[0]["msg"]


def test_a_missing_registry_is_unreadable_not_accused(tmp_path):
    base = _repo(tmp_path)
    base.joinpath("results", "gate_registry.json").unlink()
    rep, counts = _scan(base)
    assert rep == []
    assert counts == [0, 0, 0, 1]
