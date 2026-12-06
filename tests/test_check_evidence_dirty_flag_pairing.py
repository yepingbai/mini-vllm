"""A164: whether the tree was modified is one fact, recorded twice."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


class _Drop(object):
    pass


_DROP = _Drop()


def _repo(tmp_path, seen=False, named=False, row=True):
    repo = tmp_path / "repo"
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    g = repo / "benchmarks" / "results" / "gates" / "001001"
    g.mkdir(parents=True)
    data = {"kind": "gate_comparison", "run_id": "001001", "passed": False}
    cand = {}
    if seen is not _DROP:
        cand["dirty"] = seen
    if cand:
        data["candidate"] = cand
    record = {"kind": "gate", "run_id": "001001", "decision": "rejected"}
    rcand = {}
    if named is not _DROP:
        rcand["dirty"] = named
    if rcand:
        record["candidate"] = rcand
    (g / "comparison.json").write_text(json.dumps(data), encoding="utf-8")
    if row:
        (ledger / "001001.json").write_text(json.dumps(record), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_dirty_flag_pairing(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_agreeing_false_flags_are_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 1, 0]


def test_agreeing_true_flags_are_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, seen=True, named=True))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_clean_artifact_over_a_dirty_row_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, seen=False, named=True))
    assert len(rep) == 1
    assert "A164-dirty-flag-pairing" in rep[0]["check"]
    assert "True" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_a_dirty_artifact_over_a_clean_row_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, seen=True, named=False))
    assert len(rep) == 1
    assert counts == [1, 1, 1]


def test_a_zero_flag_is_not_a_boolean_claim(tmp_path):
    rep, counts = _scan(_repo(tmp_path, seen=0, named=False))
    assert rep == []
    assert counts == [1, 0, 0]


def test_a_string_flag_is_not_a_boolean_claim(tmp_path):
    rep, counts = _scan(_repo(tmp_path, seen="false", named=False))
    assert rep == []
    assert counts == [1, 0, 0]


def test_a_comparison_without_a_candidate_block_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, seen=_DROP, named=False))
    assert rep == []
    assert counts == [1, 0, 0]


def test_a_row_without_a_candidate_block_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, seen=False, named=_DROP))
    assert rep == []
    assert counts == [1, 0, 0]


def test_a_gate_without_a_ledger_row_is_not_counted(tmp_path):
    rep, counts = _scan(_repo(tmp_path, row=False))
    assert rep == []
    assert counts == [0, 0, 0]


def test_the_finding_cites_the_candidate_block(tmp_path):
    rep, _ = _scan(_repo(tmp_path, seen=True, named=False))
    assert rep[0]["path"].endswith("comparison.json")
    assert rep[0]["line"]
