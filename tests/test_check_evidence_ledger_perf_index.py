"""A51: a ledger row's perf_index must be the one its artifact states."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _repo(tmp_path, row_perf=1.04, art_perf=1.04, cited=True):
    base = tmp_path / "repo" / "benchmarks"
    (base / "ledger").mkdir(parents=True)
    gate = base / "results" / "gates" / "100001"
    gate.mkdir(parents=True)
    (gate / "no_gate.json").write_text(json.dumps({"cycle": "100001",
                                                   "perf_index": art_perf}))
    row = {"run_id": "100001", "decision": "accepted", "perf_index": row_perf,
           "gate_artifact": "benchmarks/results/gates/100001/no_gate.json"
           if cited else ""}
    (base / "ledger" / "100001.json").write_text(json.dumps(row))
    return base / "results" / "gates" / "100001"


def _scan(gate):
    rep, counts = [], []
    ce.check_ledger_artifact_perf_index(rep, [str(gate)], counts)
    return rep, counts


def test_a_row_that_repeats_its_artifact_passes(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 1, 1, 0]


def test_a_row_that_rounds_the_artifact_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, row_perf=1.04, art_perf=1.041))
    assert [r["check"] for r in rep] == ["A51-ledger-artifact-perf-index"]
    assert rep[0]["level"] == "WARN"
    assert counts == [1, 1, 0, 0]


def test_a_row_that_records_a_number_beside_an_unmeasured_artifact_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, row_perf=1.0, art_perf=None))
    assert [r["check"] for r in rep] == ["A51-ledger-artifact-perf-index"]
    assert "states None" in rep[0]["msg"]
    assert counts == [1, 1, 0, 0]


def test_a_row_that_cites_nothing_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, cited=False))
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_row_whose_artifact_is_gone_is_skipped(tmp_path):
    gate = _repo(tmp_path)
    (gate / "no_gate.json").unlink()
    rep, counts = _scan(gate)
    assert rep == []
    assert counts == [0, 0, 0, 0]
