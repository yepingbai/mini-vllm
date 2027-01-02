"""A49: the evidence a registry row names must exist, and exemptions must predate the boundary."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

ENTRIES = [
    {"run_id": "100001", "created_at": "2026-12-01T00:00:00+0800", "evidence": "comparison.json"},
    {"run_id": "100002", "created_at": "2026-12-01T00:10:00+0800", "evidence": "—"},
]
BOUNDARY = "100002"


def _payload(entries=None, boundary=BOUNDARY, exempt=None):
    return {
        "entries": ENTRIES if entries is None else entries,
        "invariant": {"boundary_run_id": boundary,
                      "exempt_run_ids": ["100001"] if exempt is None else exempt},
    }


def _repo(tmp_path, payload=None, evidence=True):
    base = tmp_path / "repo" / "benchmarks"
    (base / "ledger").mkdir(parents=True)
    (base / "ledger" / "100001.json").write_text("{}")
    gate = base / "results" / "gates" / "100001"
    gate.mkdir(parents=True)
    if evidence:
        (gate / "comparison.json").write_text("{}")
    (base / "results" / "gates" / "100002").mkdir(parents=True)
    if payload is None:
        payload = _payload()
    (base / "results" / "gate_registry.json").write_text(json.dumps(payload))
    return base


def _scan(base):
    rep, counts = [], []
    ce.check_registry_evidence(rep, [str(base / "results" / "gates" / "100001")], counts)
    return rep, counts


def test_a_registry_whose_evidence_exists_passes(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 3, 3, 0]


def test_evidence_the_archive_does_not_hold_is_caught(tmp_path):
    rep, counts = _scan(_repo(tmp_path, evidence=False))
    assert [r["check"] for r in rep] == ["A49-registry-evidence-unbound"]
    assert "comparison.json" in rep[0]["msg"]
    assert counts == [1, 3, 2, 0]


def test_an_exemption_recorded_after_the_boundary_is_caught(tmp_path):
    payload = _payload(boundary="100001", exempt=["100002"])
    rep, counts = _scan(_repo(tmp_path, payload))
    assert [r["check"] for r in rep] == ["A49-registry-evidence-unbound"]
    assert "after the boundary" in rep[0]["msg"]
    assert counts == [1, 3, 2, 0]


def test_a_boundary_that_is_not_a_row_is_caught(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _payload(boundary="999999")))
    assert [r["check"] for r in rep] == ["A49-registry-evidence-unbound"]
    assert "not a row" in rep[0]["msg"]
    assert counts == [1, 3, 1, 0]


def test_a_missing_registry_is_unreadable_not_matched(tmp_path):
    base = _repo(tmp_path)
    base.joinpath("results", "gate_registry.json").unlink()
    rep, counts = _scan(base)
    assert rep == []
    assert counts == [0, 0, 0, 1]
