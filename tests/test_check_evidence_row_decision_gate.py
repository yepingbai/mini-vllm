"""A150: a row's G3 bit must agree with the decision it reports."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _repo(tmp_path, rows=None, sub="repo"):
    """Build a repo whose ledger holds the given rows (name -> row dict)."""
    repo = tmp_path / sub
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    for name, row in (rows or {}).items():
        (ledger / name).write_text(json.dumps(row), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_row_decision_gate(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def _row(decision, bit, gates=None):
    row = {"decision": decision}
    if gates is not None:
        row["gates"] = gates
    elif bit is not None or bit is None:
        row["gates"] = {"G1_accuracy": True, "G3_performance": bit}
    return row


def test_agreeing_rows_are_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {
        "001001.json": _row("accepted", True),
        "001002.json": _row("rejected", False),
    }))
    assert rep == []
    assert counts == [2, 2, 0]


def test_a_rejected_row_claiming_the_gate_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"001003.json": _row("rejected", True)}))
    assert len(rep) == 1
    assert "A150-row-decision-gate" in rep[0]["check"]
    assert "'rejected'" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_an_accepted_row_denying_the_gate_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"001004.json": _row("accepted", False)}))
    assert len(rep) == 1
    assert "A150-row-decision-gate" in rep[0]["check"]
    assert "'accepted'" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_a_null_bit_is_not_evaluated(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"001005.json": _row("rejected", None)}))
    assert rep == []
    assert counts == [1, 0, 0]


def test_a_row_without_a_gates_block_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {
        "001006.json": {"decision": "rejected"},
    }))
    assert rep == []
    assert counts == [1, 0, 0]


def test_a_gates_block_without_the_bit_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {
        "001007.json": {"decision": "rejected", "gates": {"G1_accuracy": True}},
    }))
    assert rep == []
    assert counts == [1, 0, 0]


def test_a_timeout_row_denying_the_gate_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {
        "001008.json": _row("timeout", False),
        "001009.json": _row("inconclusive", False),
    }))
    assert rep == []
    assert counts == [2, 2, 0]


def test_only_the_disagreeing_row_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {
        "001010.json": _row("accepted", True),
        "001011.json": _row("rejected", False),
        "001012.json": _row("rejected", True),
        "001013.json": _row("timeout", False),
    }))
    assert len(rep) == 1
    assert "001012.json" in rep[0]["msg"]
    assert counts == [4, 4, 1]
