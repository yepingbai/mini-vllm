"""A52: a ledger row's verdict must be the one its artifact states."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _repo(tmp_path, row_decision="rejected", art_decision="rejected", cited=True):
    base = tmp_path / "repo" / "benchmarks"
    (base / "ledger").mkdir(parents=True)
    gate = base / "results" / "gates" / "100001"
    gate.mkdir(parents=True)
    (gate / "no_gate.json").write_text(json.dumps({"cycle": "100001",
                                                  "decision": art_decision}))
    row = {"run_id": "100001", "decision": row_decision,
           "gate_artifact": "benchmarks/results/gates/100001/no_gate.json"
           if cited else ""}
    (base / "ledger" / "100001.json").write_text(json.dumps(row))
    return base / "results" / "gates" / "100001"


def _scan(gate):
    rep, counts = [], []
    ce.check_ledger_artifact_decision(rep, [str(gate)], counts)
    return rep, counts


def test_a_row_that_repeats_its_artifact_passes(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 1, 1, 0]


def test_an_annotated_verdict_on_either_side_still_matches(tmp_path):
    rep, counts = _scan(_repo(
        tmp_path,
        row_decision="rejected (gate-inert correctness landing, no gate burned)",
        art_decision="rejected (Config validation landing, no gate burned)"))
    assert rep == []
    assert counts == [1, 1, 1, 0]


def test_a_row_that_files_a_timeout_as_rejected_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, row_decision="timeout",
                             art_decision="rejected"))
    assert [r["check"] for r in rep] == ["A52-ledger-artifact-decision"]
    assert rep[0]["level"] == "WARN"
    assert "timeout" in rep[0]["msg"]
    assert counts == [1, 1, 0, 0]


def test_a_row_that_cites_nothing_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, cited=False))
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_an_artifact_with_no_verdict_is_skipped(tmp_path):
    gate = _repo(tmp_path)
    (gate / "no_gate.json").write_text(json.dumps({"cycle": "100001"}))
    rep, counts = _scan(gate)
    assert rep == []
    assert counts == [0, 0, 0, 0]
