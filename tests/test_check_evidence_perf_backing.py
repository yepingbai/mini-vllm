"""A61: a row that states a measured index must have its comparison.json."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _repo(tmp_path, perf_index, decision="accepted", name="124002",
          artifact=True):
    base = tmp_path / "repo"
    (base / "benchmarks" / "ledger").mkdir(parents=True)
    row = base / "benchmarks" / "ledger" / f"{name}.json"
    row.write_text(json.dumps({"run_id": name, "decision": decision,
                               "perf_index": perf_index}))
    gate = base / "benchmarks" / "results" / "gates" / name
    gate.mkdir(parents=True)
    if artifact:
        (gate / "comparison.json").write_text(json.dumps({"run_id": name}))
    return row


def _scan(row):
    rep, counts = [], []
    ce.check_perf_claim_backed(rep, [str(row)], counts)
    return rep, counts


def test_unbacked_index_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, 1.130756, artifact=False))
    assert len(rep) == 1
    assert rep[0]["check"] == "A61-perf-claim-unbacked"
    assert rep[0]["level"] == "WARN"
    assert "1.130756" in rep[0]["msg"]
    assert counts == [1, 0, 1]


def test_backed_index_is_quiet(tmp_path):
    rep, counts = _scan(_repo(tmp_path, 1.0995))
    assert rep == []
    assert counts == [1, 1, 0]


def test_no_gate_one_is_not_a_claim(tmp_path):
    rep, counts = _scan(_repo(tmp_path, 1.0, decision="rejected",
                              artifact=False))
    assert rep == []
    assert counts == [0, 0, 0]


def test_missing_index_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, None, artifact=False))
    assert rep == []
    assert counts == [0, 0, 0]


def test_boolean_index_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, True, artifact=False))
    assert rep == []
    assert counts == [0, 0, 0]


def test_no_ledger_dir_is_quiet(tmp_path):
    rep, counts = [], []
    ce.check_perf_claim_backed(rep, [str(tmp_path)], counts)
    assert rep == []
    assert counts == [0, 0, 0]
