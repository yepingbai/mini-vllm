"""A42: a cycle's artifact against the row count the archive held then."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

NOTE = ("lane done. Measured after publish, on {n} rows: 1 board, 5 values. "
        "Deviation stated on purpose.")


def _scan(tmp_path, claim, cycles=("200001", "200002")):
    base = tmp_path / "repo" / "benchmarks"
    gates = base / "results" / "gates"
    ledger = base / "ledger"
    for d in (gates, ledger):
        d.mkdir(parents=True)
    for i, cycle in enumerate(cycles):
        (ledger / f"{cycle}.json").write_text(json.dumps(
            {"run_id": cycle, "created_at": f"2026-12-0{i + 1}T00:00:00+0800",
             "decision": "rejected"}))
        gdir = gates / cycle
        gdir.mkdir()
        (gdir / "no_gate.json").write_text(json.dumps(
            {"cycle": cycle, "notes": NOTE.format(n=claim(i) if callable(claim) else claim)}))
    rep, counts = [], []
    ce.check_artifact_row_claim(rep, [str(gates)], counts)
    return rep, counts


def test_the_writers_own_count_passes(tmp_path):
    rep, counts = _scan(tmp_path, lambda i: i + 1)
    assert rep == []
    assert counts == [2, 2, 2, 0]


def test_a_count_taken_before_the_rows_own_row_is_reported(tmp_path):
    rep, counts = _scan(tmp_path, lambda i: i)  # 0-based: undercounts by one
    assert [r["check"] for r in rep] == ["A42-artifact-row-count"] * 2
    assert rep[0]["level"] == "WARN"
    assert "off by +1" in rep[0]["msg"]
    assert counts == [2, 2, 0, 0]


def test_a_cycle_with_no_row_is_unresolved_not_accused(tmp_path):
    base = tmp_path / "repo" / "benchmarks"
    gdir = base / "results" / "gates" / "299999"
    (base / "ledger").mkdir(parents=True)
    gdir.mkdir(parents=True)
    (gdir / "no_gate.json").write_text(json.dumps(
        {"cycle": "299999", "notes": NOTE.format(n=7)}))
    rep, counts = [], []
    ce.check_artifact_row_claim(rep, [str(base / "results" / "gates")], counts)
    assert rep == []
    assert counts == [0, 0, 0, 1]
