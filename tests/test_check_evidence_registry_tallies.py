"""A46: the registry's tallies must be a count of its own entries."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

ENTRIES = [
    {"run_id": "100001", "decision": "rejected", "status": "not_assessed"},
    {"run_id": "100002", "decision": "rejected", "status": "measured_clean"},
    {"run_id": "100003", "decision": "accepted", "status": "measured_clean"},
]


def _tables(entries):
    by_decision = {}
    by_status = {}
    for entry in entries:
        dec, status = entry["decision"], entry["status"]
        by_decision.setdefault(dec, {})[status] = (
            by_decision.setdefault(dec, {}).get(status, 0) + 1)
        by_status[status] = by_status.get(status, 0) + 1
    summary = {
        "entries": len(entries),
        "gates_assessed_clean": by_status.get("measured_clean", 0),
        "measured_entries": (by_status.get("measured_clean", 0)
                             + by_status.get("measured_unstable", 0)),
        "measured_unstable": by_status.get("measured_unstable", 0),
        "not_assessed": by_status.get("not_assessed", 0),
        "recorded_true_unmeasured": by_status.get("recorded_true_unmeasured", 0),
    }
    return {"entries": entries, "by_decision": by_decision,
            "by_status": by_status, "summary": summary}


def _repo(tmp_path, payload=None):
    base = tmp_path / "repo" / "benchmarks"
    (base / "ledger").mkdir(parents=True)
    (base / "ledger" / "100001.json").write_text("{}")
    (base / "results" / "gates" / "x").mkdir(parents=True)
    if payload is None:
        payload = _tables(ENTRIES)
    (base / "results" / "gate_registry.json").write_text(json.dumps(payload))
    return base


def _scan(base):
    rep, counts = [], []
    ce.check_registry_tallies(rep, [str(base / "results" / "gates" / "x")], counts)
    return rep, counts


def test_a_registry_that_counts_its_own_rows_passes(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 11, 11, 0]


def test_a_per_decision_tally_that_drifted_is_caught(tmp_path):
    payload = _tables(ENTRIES)
    payload["by_decision"]["rejected"]["measured_clean"] = 2
    rep, counts = _scan(_repo(tmp_path, payload))
    assert [r["check"] for r in rep] == ["A46-registry-tally-drift"]
    assert "by_decision" in rep[0]["msg"]
    assert counts == [1, 11, 9, 0]


def test_a_status_total_that_disagrees_with_its_own_column_is_caught(tmp_path):
    payload = _tables(ENTRIES)
    payload["by_status"]["measured_clean"] = 3
    rep, counts = _scan(_repo(tmp_path, payload))
    assert [r["check"] for r in rep] == ["A46-registry-tally-drift"]
    assert "by_status" in rep[0]["msg"]
    assert counts == [1, 11, 8, 0]


def test_a_summary_headline_that_its_tables_do_not_support_is_caught(tmp_path):
    payload = _tables(ENTRIES)
    payload["summary"]["measured_entries"] = 7
    rep, counts = _scan(_repo(tmp_path, payload))
    assert [r["check"] for r in rep] == ["A46-registry-tally-drift"]
    assert "measured_entries" in rep[0]["msg"]
    assert counts == [1, 11, 10, 0]


def test_a_missing_registry_is_unreadable_not_matched(tmp_path):
    base = _repo(tmp_path)
    base.joinpath("results", "gate_registry.json").unlink()
    rep, counts = _scan(base)
    assert rep == []
    assert counts == [0, 0, 0, 1]
