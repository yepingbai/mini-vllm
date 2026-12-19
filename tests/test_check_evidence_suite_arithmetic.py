"""A48: a record's own suite numbers must agree with each other."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _repo(tmp_path, passed=10, baseline=8, delta=2, raw="10 passed, 1 warning",
          shipped=10):
    base = tmp_path / "repo" / "benchmarks"
    (base / "ledger").mkdir(parents=True)
    (base / "ledger" / "100001.json").write_text("{}")
    gate = base / "results" / "gates" / "100001"
    gate.mkdir(parents=True)
    (gate / "no_gate.json").write_text(json.dumps({
        "cycle": "100001",
        "test_suite": {"passed": passed, "baseline": baseline, "delta": delta,
                       "raw": raw, "failed": 0},
    }))
    (gate / "pytest.json").write_text(json.dumps({"passed": shipped, "failed": 0}))
    return base / "results" / "gates" / "100001"


def _scan(gate):
    rep, counts = [], []
    ce.check_test_suite_arithmetic(rep, [str(gate)], counts)
    return rep, counts


def test_a_record_whose_numbers_agree_passes(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 3, 3, 0]


def test_prose_that_contradicts_the_int_beside_it_is_an_error(tmp_path):
    rep, counts = _scan(_repo(tmp_path, raw="9 passed, 1 warning"))
    assert [r["check"] for r in rep] == ["A48-suite-arithmetic"]
    assert rep[0]["level"] == "ERROR"
    assert counts == [1, 3, 2, 0]


def test_a_delta_that_is_not_its_own_subtraction_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, delta=5))
    assert [r["check"] for r in rep] == ["A48-suite-delta"]
    assert rep[0]["level"] == "WARN"
    assert counts == [1, 3, 2, 0]


def test_a_shipped_pytest_count_that_disagrees_is_advisory(tmp_path):
    rep, counts = _scan(_repo(tmp_path, shipped=11))
    assert [r["check"] for r in rep] == ["A48-suite-pair"]
    assert rep[0]["level"] == "WARN"
    assert counts == [1, 3, 2, 0]


def test_an_artifact_with_no_int_passed_is_skipped(tmp_path):
    gate = _repo(tmp_path)
    payload = json.loads((gate / "no_gate.json").read_text())
    payload["test_suite"] = {"result": "10 passed"}
    (gate / "no_gate.json").write_text(json.dumps(payload))
    rep, counts = _scan(gate)
    assert rep == []
    assert counts == [0, 0, 0, 0]
