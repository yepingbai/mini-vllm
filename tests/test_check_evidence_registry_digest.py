"""A44: the committed gate registry must pin the archive it is committed with."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402
import gate_registry  # noqa: E402


def _repo(tmp_path, rows=("a", "b")):
    base = tmp_path / "repo" / "benchmarks"
    ledger = base / "ledger"
    ledger.mkdir(parents=True)
    for run_id in rows:
        (ledger / f"{run_id}.json").write_text(json.dumps(
            {"run_id": run_id, "decision": "rejected", "created_at": "2026-12-01T00:00:00"}))
    (base / "results" / "gates" / "a").mkdir(parents=True)
    return base, ledger


def _write_registry(base, digest):
    (base / "results" / "gate_registry.json").write_text(json.dumps({"ledger_digest": digest}))


def _scan(base):
    counts = []
    rep = []
    ce.check_registry_digest(rep, [str(base / "results" / "gates" / "a")], counts)
    return rep, counts


def test_a_registry_that_pins_the_committed_rows_passes(tmp_path):
    base, ledger = _repo(tmp_path)
    _write_registry(base, gate_registry._digest(ledger))
    rep, counts = _scan(base)
    assert rep == []
    assert counts == [1, 1, 1, 0]


def test_a_row_added_after_the_registry_was_built_is_caught(tmp_path):
    base, ledger = _repo(tmp_path)
    _write_registry(base, gate_registry._digest(ledger))
    (ledger / "c.json").write_text(json.dumps({"run_id": "c", "decision": "rejected"}))
    rep, counts = _scan(base)
    assert [r["check"] for r in rep] == ["A44-registry-digest-drift"]
    assert "one rebuild behind" in rep[0]["msg"] and counts == [1, 1, 0, 0]


def test_a_row_edited_in_place_is_caught(tmp_path):
    base, ledger = _repo(tmp_path)
    _write_registry(base, gate_registry._digest(ledger))
    (ledger / "a.json").write_text(json.dumps({"run_id": "a", "decision": "accepted"}))
    rep, _ = _scan(base)
    assert [r["check"] for r in rep] == ["A44-registry-digest-drift"]


def test_a_missing_registry_is_unreadable_not_accused(tmp_path):
    base, _ = _repo(tmp_path)
    rep, counts = _scan(base)
    assert rep == []
    assert counts == [0, 0, 0, 1]
