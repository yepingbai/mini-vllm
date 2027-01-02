"""A246 -- the artifact a ledger row points at must be the run the row describes.

A row carries ``gate_artifact``, the record its numbers were read from. A52 compares the
two decisions, but the pointer itself was never followed, so a row could cite another
cycle's record or a path that left the tree. The arm resolves the path and requires the
record's ``kind`` and (where published) its ``cycle`` to be the row's own.
"""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _row(tmp_path, name="211004", row_extra=None, artifact=None, artifact_body=None, create=True):
    repo = tmp_path / "repo"
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    gdir = repo / "benchmarks" / "results" / "gates" / name
    gdir.mkdir(parents=True, exist_ok=True)
    rel = artifact if artifact is not None else f"benchmarks/results/gates/{name}/no_gate.json"
    body = {"kind": "no_gate", "cycle": name}
    if artifact_body is not None:
        body = artifact_body
    target = os.path.normpath(os.path.join(str(repo), rel))
    if create and not os.path.isabs(rel) and not rel.startswith("/tmp"):
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w", encoding="utf-8") as f:
            json.dump(body, f)
    row = {"run_id": name, "kind": "no_gate", "decision": "rejected", "gate_artifact": rel}
    if row_extra:
        row.update(row_extra)
    (ledger / f"{name}.json").write_text(json.dumps(row), encoding="utf-8")
    return ledger


def _scan(paths):
    rep, counts = [], []
    ce.check_ledger_gate_artifact_link(rep, paths, counts)
    return rep, counts


def test_own_record_resolves(tmp_path):
    ledger = _row(tmp_path)
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [1, 1, 0, 0]


def test_record_without_cycle_makes_no_cycle_claim(tmp_path):
    ledger = _row(tmp_path, artifact_body={"kind": "no_gate"})
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [1, 1, 0, 0]


def test_missing_file_is_reported(tmp_path):
    ledger = _row(tmp_path, artifact="benchmarks/results/gates/211004/gone.json", create=False)
    rep, counts = _scan([str(ledger)])
    assert len(rep) == 1
    assert rep[0]["check"] == "A246-ledger-gate-artifact-link"
    assert rep[0]["level"] == "WARN"
    assert counts == [1, 0, 1, 0]


def test_another_cycles_record_is_reported(tmp_path):
    ledger = _row(tmp_path, artifact_body={"kind": "no_gate", "cycle": "210057"})
    rep, counts = _scan([str(ledger)])
    assert len(rep) == 1
    assert "cycle" in rep[0]["msg"]
    assert counts == [1, 0, 0, 1]


def test_other_kind_is_reported(tmp_path):
    ledger = _row(tmp_path, artifact_body={"kind": "gated", "cycle": "211004"})
    rep, counts = _scan([str(ledger)])
    assert len(rep) == 1
    assert "kind" in rep[0]["msg"]
    assert counts == [1, 0, 0, 1]


def test_absolute_path_makes_no_claim(tmp_path):
    ledger = _row(tmp_path, artifact="/tmp/gate211004/comparison.json")
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_row_without_the_field_makes_no_claim(tmp_path):
    ledger = _row(tmp_path, row_extra={"gate_artifact": None})
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_empty_path_makes_no_claim(tmp_path):
    ledger = _row(tmp_path, row_extra={"gate_artifact": "  "})
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_dot_slash_prefix_resolves(tmp_path):
    ledger = _row(tmp_path, artifact="./benchmarks/results/gates/211004/no_gate.json")
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [1, 1, 0, 0]


def test_unreadable_record_makes_no_run_claim(tmp_path):
    ledger = _row(tmp_path)
    bad = os.path.join(os.path.dirname(os.path.dirname(str(ledger))),
                       "benchmarks", "results", "gates", "211004", "no_gate.json")
    with open(bad, "w", encoding="utf-8") as f:
        f.write("{not json")
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [1, 1, 0, 0]


def test_unreadable_row_is_skipped(tmp_path):
    ledger = _row(tmp_path)
    bad = os.path.join(str(ledger), "211004.json")
    with open(bad, "w", encoding="utf-8") as f:
        f.write("{not json")
    rep, counts = _scan([str(ledger)])
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_tree_without_ledger_root_is_silent(tmp_path):
    rep, counts = _scan([str(tmp_path / "nowhere")])
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_two_rows_are_counted_separately(tmp_path):
    ledger = _row(tmp_path, name="211004")
    _row(tmp_path, name="210057", artifact_body={"kind": "no_gate", "cycle": "205454"})
    rep, counts = _scan([str(ledger)])
    assert len(rep) == 1
    assert counts == [2, 1, 0, 1]


def test_row_kind_absent_is_compared_to_none(tmp_path):
    ledger = _row(tmp_path, row_extra={"kind": None}, artifact_body={"kind": "gated", "cycle": "211004"})
    rep, counts = _scan([str(ledger)])
    assert len(rep) == 1
    assert counts == [1, 0, 0, 1]
