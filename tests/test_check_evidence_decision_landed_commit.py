"""A56: a decision's landed.commit must be a commit a reader can resolve."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

SHA = "0123456789abcdef0123456789abcdef01234567"


def _repo(tmp_path, landed, approved=True, name="100001"):
    base = tmp_path / "repo"
    (base / "benchmarks" / "ledger").mkdir(parents=True)
    gate = base / "benchmarks" / "results" / "gates" / name
    gate.mkdir(parents=True)
    doc = {"cycle": name}
    if approved:
        doc["approved"] = {"id": f"{name}-lane", "landed": landed}
    (gate / "proposals_decision.json").write_text(json.dumps(doc))
    (base / "benchmarks" / "ledger" / f"{name}.json").write_text(
        json.dumps({"run_id": name, "decision": "rejected"}))
    return gate


def _scan(gate):
    rep, counts = [], []
    ce.check_decision_landed_commit(rep, [str(gate)], counts)
    return rep, counts


def test_a_full_sha_is_accepted(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"commit": SHA, "files": []}))
    assert rep == []
    assert counts == [1, 1, 1, 0]


def test_a_pending_placeholder_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"commit": "PENDING", "files": []}))
    assert [r["check"] for r in rep] == ["A56-landed-commit-unresolvable"]
    assert rep[0]["level"] == "WARN"
    assert "PENDING" in rep[0]["msg"]
    assert rep[0]["line"] == ":1"
    assert counts == [1, 1, 0, 1]


def test_an_abbreviated_sha_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"commit": SHA[:7], "files": []}))
    assert [r["check"] for r in rep] == ["A56-landed-commit-unresolvable"]
    assert SHA[:7] in rep[0]["msg"]
    assert counts == [1, 1, 0, 1]


def test_a_landed_block_without_a_commit_is_not_judged(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"files": ["scripts/x.py"]}))
    assert rep == []
    assert counts == [1, 0, 0, 0]


def test_a_decision_without_an_approved_block_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, {"commit": "PENDING"}, approved=False))
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_a_tree_without_a_gates_directory_is_skipped(tmp_path):
    base = tmp_path / "repo"
    (base / "benchmarks" / "ledger").mkdir(parents=True)
    (base / "benchmarks" / "ledger" / "100001.json").write_text("{}")
    rep, counts = [], []
    ce.check_decision_landed_commit(rep, [str(base / "benchmarks" / "ledger")], counts)
    assert rep == []
    assert counts == [0, 0, 0, 0]
