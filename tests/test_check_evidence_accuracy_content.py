"""A62: a row's accuracy claim must match the record that produced it."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _repo(tmp_path, claimed, recorded=None, name="125017"):
    base = tmp_path / "repo"
    (base / "benchmarks" / "ledger").mkdir(parents=True)
    row = base / "benchmarks" / "ledger" / f"{name}.json"
    row.write_text(json.dumps({"run_id": name, "accuracy": claimed}))
    gate = base / "benchmarks" / "results" / "gates" / name
    gate.mkdir(parents=True)
    if recorded is not None:
        (gate / "accuracy.json").write_text(json.dumps(recorded))
    return row


def _scan(row):
    rep, counts = [], []
    ce.check_accuracy_claim_content(rep, [str(row)], counts)
    return rep, counts


def test_contradicted_exact_is_flagged(tmp_path):
    row = _repo(tmp_path,
                {"passed": True, "mode": "exact", "exact": 12, "total": 12},
                {"mode": "exact", "exact": 11, "total": 12})
    rep, counts = _scan(row)
    assert len(rep) == 1
    assert rep[0]["check"] == "A62-accuracy-claim-contradicted"
    assert rep[0]["level"] == "WARN"
    assert "row=12" in rep[0]["msg"] and "artifact=11" in rep[0]["msg"]
    assert counts == [1, 3, 1]


def test_agreeing_claim_is_quiet(tmp_path):
    row = _repo(tmp_path,
                {"passed": True, "mode": "exact", "exact": 12, "total": 12},
                {"mode": "exact", "exact": 12, "total": 12})
    rep, counts = _scan(row)
    assert rep == []
    assert counts == [1, 3, 0]


def test_contradicted_mode_is_flagged(tmp_path):
    row = _repo(tmp_path, {"mode": "exact", "exact": 12, "total": 12},
                {"mode": "token", "exact": 12, "total": 12})
    rep, counts = _scan(row)
    assert len(rep) == 1
    assert "mode" in rep[0]["msg"]
    assert counts == [1, 3, 1]


def test_null_fields_state_nothing(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"passed": True, "mode": None,
                                         "exact": None, "total": None},
                              {"mode": "exact", "exact": 12, "total": 12}))
    assert rep == []
    assert counts == [0, 0, 0]


def test_missing_artifact_is_left_to_a60(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"mode": "exact", "exact": 12},
                              None))
    assert rep == []
    assert counts == [0, 0, 0]


def test_no_ledger_dir_is_quiet(tmp_path):
    rep, counts = [], []
    ce.check_accuracy_claim_content(rep, [str(tmp_path)], counts)
    assert rep == []
    assert counts == [0, 0, 0]
