"""A59: a gate's stated suite count must match the pytest.json beside it."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _repo(tmp_path, stated, held, name="122004"):
    base = tmp_path / "repo"
    (base / "benchmarks" / "ledger").mkdir(parents=True)
    (base / "benchmarks" / "ledger" / f"{name}.json").write_text(
        json.dumps({"run_id": name, "decision": "rejected"}))
    gate = base / "benchmarks" / "results" / "gates" / name
    gate.mkdir(parents=True)
    (gate / "no_gate.json").write_text(
        json.dumps({"cycle": name, "test_suite": {"passed": stated}}))
    (gate / "pytest.json").write_text(json.dumps({"passed": held}))
    return gate


def _scan(gate):
    rep, counts = [], []
    ce.check_suite_count_matches_artifact(rep, [str(gate)], counts)
    return rep, counts


def test_disagreement_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, 1291, 1278))
    assert len(rep) == 1
    assert rep[0]["check"] == "A59-suite-count-mismatch"
    assert rep[0]["level"] == "WARN"
    assert "1291" in rep[0]["msg"] and "1278" in rep[0]["msg"]
    assert counts == [1, 0, 1]


def test_agreement_is_quiet(tmp_path):
    rep, counts = _scan(_repo(tmp_path, 1707, 1707))
    assert rep == []
    assert counts == [1, 1, 0]


def test_zero_beside_a_count_is_flagged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, 0, 992))
    assert len(rep) == 1
    assert counts == [1, 0, 1]


def test_missing_pytest_artifact_is_skipped(tmp_path):
    base = tmp_path / "repo"
    (base / "benchmarks" / "ledger").mkdir(parents=True)
    (base / "benchmarks" / "ledger" / "122004.json").write_text(
        json.dumps({"run_id": "122004"}))
    gate = base / "benchmarks" / "results" / "gates" / "122004"
    gate.mkdir(parents=True)
    (gate / "no_gate.json").write_text(
        json.dumps({"test_suite": {"passed": 1707}}))
    rep, counts = _scan(gate)
    assert rep == []
    assert counts == [0, 0, 0]


def test_non_integer_count_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, None, 1707))
    assert rep == []
    assert counts == [0, 0, 0]


def test_no_gates_dir_is_quiet(tmp_path):
    rep, counts = [], []
    ce.check_suite_count_matches_artifact(rep, [str(tmp_path)], counts)
    assert rep == []
    assert counts == [0, 0, 0]
