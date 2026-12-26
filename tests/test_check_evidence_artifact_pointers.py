"""A200 -- a path a record points at must still resolve in the tree."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _scan(tmp_path, files):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    for rel, content in files.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")
    rep = []
    counts = []
    ce.check_artifact_pointers(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def _receipt(tmp_path, rel="benchmarks/results/gates/1/pytest.json"):
    path = tmp_path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{}", encoding="utf-8")
    return rel


def test_pointers_that_resolve_are_clean(tmp_path):
    rel = _receipt(tmp_path)
    row = {"run_id": "1", "test_suite": {"artifact": rel}}
    rep, counts = _scan(tmp_path, {"benchmarks/ledger/1.json": row})
    assert rep == []
    assert counts == [2, 1, 0]


def test_missing_receipt_fires(tmp_path):
    row = {"run_id": "1", "test_suite": {"artifact": "benchmarks/results/gates/1/pytest.json"}}
    rep, counts = _scan(tmp_path, {"benchmarks/ledger/1.json": row})
    assert counts == [1, 1, 1]
    assert rep[0]["check"] == "A200-artifact-pointer"
    assert rep[0]["level"] == "WARN"
    assert "test_suite.artifact" in rep[0]["msg"]
    assert "benchmarks/results/gates/1/pytest.json" in rep[0]["msg"]


def test_missing_decision_record_fires(tmp_path):
    art = {"cycle": "9", "proposals": {"record": "benchmarks/results/gates/9/proposals_decision.json"}}
    rep, counts = _scan(tmp_path, {"benchmarks/results/gates/9/no_gate.json": art})
    assert counts == [1, 1, 1]
    assert "proposals.record" in rep[0]["msg"]


def test_empty_pointer_is_not_a_claim(tmp_path):
    row = {"run_id": "1", "test_suite": {"artifact": ""}}
    rep, counts = _scan(tmp_path, {"benchmarks/ledger/1.json": row})
    assert rep == []
    assert counts == [1, 0, 0]


def test_pointer_to_a_directory_resolves(tmp_path):
    (tmp_path / "benchmarks" / "results" / "gates" / "1").mkdir(parents=True)
    row = {"run_id": "1", "test_suite": {"artifact": "benchmarks/results/gates/1"}}
    rep, counts = _scan(tmp_path, {"benchmarks/ledger/1.json": row})
    assert rep == []
    assert counts == [1, 1, 0]


def test_pointer_escaping_the_repository_fires(tmp_path):
    row = {"run_id": "1", "test_suite": {"artifact": "../../../../etc/hostname"}}
    rep, counts = _scan(tmp_path, {"benchmarks/ledger/1.json": row})
    assert counts == [1, 1, 1]


def test_absolute_pointer_outside_the_repository_fires(tmp_path):
    row = {"run_id": "1", "test_suite": {"artifact": "/etc/hostname"}}
    rep, counts = _scan(tmp_path, {"benchmarks/ledger/1.json": row})
    assert counts == [1, 1, 1]


def test_pointer_block_that_is_not_an_object_is_skipped(tmp_path):
    row = {"run_id": "1", "test_suite": ["benchmarks/x.json"]}
    rep, counts = _scan(tmp_path, {"benchmarks/ledger/1.json": row})
    assert rep == []
    assert counts == [1, 0, 0]


def test_row_without_pointers_is_still_counted_as_read(tmp_path):
    rep, counts = _scan(tmp_path, {"benchmarks/ledger/1.json": {"run_id": "1"}})
    assert rep == []
    assert counts == [1, 0, 0]


def test_unreadable_document_is_skipped(tmp_path):
    rep, counts = _scan(tmp_path, {"benchmarks/ledger/1.json": '{"run_id": '})
    assert rep == []
    assert counts == [0, 0, 0]


def test_both_pointer_fields_in_one_document_are_claims(tmp_path):
    rel = _receipt(tmp_path, "benchmarks/results/gates/2/pytest.json")
    _receipt(tmp_path, "benchmarks/results/gates/2/proposals_decision.json")
    art = {"cycle": "2",
           "proposals": {"record": "benchmarks/results/gates/2/proposals_decision.json"},
           "test_suite": {"artifact": rel}}
    rep, counts = _scan(tmp_path, {"benchmarks/results/gates/2/no_gate.json": art})
    assert rep == []
    assert counts == [3, 2, 0]


def test_message_names_the_record_and_the_path(tmp_path):
    row = {"run_id": "1", "test_suite": {"artifact": "benchmarks/results/gates/1/gone.json"}}
    rep, counts = _scan(tmp_path, {"benchmarks/ledger/1.json": row})
    assert "benchmarks/ledger/1.json" in rep[0]["msg"]
    assert "does not resolve inside the repository" in rep[0]["msg"]
    assert rep[0]["path"].endswith("benchmarks/ledger/1.json")
