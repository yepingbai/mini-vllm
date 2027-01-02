"""A60: a row that states an accuracy result must have the artifact behind it."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _repo(tmp_path, accuracy, name="123001", artifact=True):
    base = tmp_path / "repo"
    (base / "benchmarks" / "ledger").mkdir(parents=True)
    (base / "benchmarks" / "ledger" / f"{name}.json").write_text(
        json.dumps({"run_id": name, "decision": "rejected", "accuracy": accuracy}))
    gate = base / "benchmarks" / "results" / "gates" / name
    gate.mkdir(parents=True)
    if artifact:
        (gate / "accuracy.json").write_text(json.dumps({"exact": 12}))
    return base / "benchmarks" / "ledger" / f"{name}.json"


def _scan(row):
    rep, counts = [], []
    ce.check_accuracy_claim_backed(rep, [str(row)], counts)
    return rep, counts


def test_unbacked_claim_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"passed": True, "exact": 12},
                              artifact=False))
    assert len(rep) == 1
    assert rep[0]["check"] == "A60-accuracy-claim-unbacked"
    assert rep[0]["level"] == "WARN"
    assert "123001" in rep[0]["msg"]
    assert counts == [1, 0, 1]


def test_backed_claim_is_quiet(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"passed": True, "exact": 12}))
    assert rep == []
    assert counts == [1, 1, 0]


def test_positive_exact_alone_is_a_claim(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"exact": 12}, artifact=False))
    assert len(rep) == 1
    assert counts == [1, 0, 1]


def test_failed_accuracy_is_not_a_claim(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"passed": False, "exact": 0},
                              artifact=False))
    assert rep == []
    assert counts == [0, 0, 0]


def test_missing_accuracy_block_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, None, artifact=False))
    assert rep == []
    assert counts == [0, 0, 0]


def test_no_ledger_dir_is_quiet(tmp_path):
    rep, counts = [], []
    ce.check_accuracy_claim_backed(rep, [str(tmp_path)], counts)
    assert rep == []
    assert counts == [0, 0, 0]
