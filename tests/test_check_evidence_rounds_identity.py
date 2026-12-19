"""A167: the passes a comparison reports are the passes its row files."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

ROUNDS = [
    {"round": 1, "order": "ABBA", "cases": {"decode_b8": {"primary_tok_s": 78.7}},
     "start_order": "baseline"},
    {"round": 2, "order": "BAAB", "cases": {"decode_b8": {"primary_tok_s": 78.8}},
     "start_order": "candidate"},
]


class _Drop(object):
    pass


_DROP = _Drop()


def _repo(tmp_path, seen=None, named=None, row=True):
    repo = tmp_path / "repo"
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    g = repo / "benchmarks" / "results" / "gates" / "001001"
    g.mkdir(parents=True)
    data = {"kind": "gate_comparison", "run_id": "001001", "passed": False}
    if seen is not _DROP:
        data["rounds"] = json.loads(json.dumps(ROUNDS)) if seen is None else seen
    record = {"kind": "gate", "run_id": "001001", "decision": "rejected"}
    if named is not _DROP:
        record["rounds"] = json.loads(json.dumps(ROUNDS)) if named is None else named
    (g / "comparison.json").write_text(json.dumps(data), encoding="utf-8")
    if row:
        (ledger / "001001.json").write_text(json.dumps(record), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_rounds_identity(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_identical_rounds_are_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 2, 0]


def test_a_drifted_sample_is_reported(tmp_path):
    named = json.loads(json.dumps(ROUNDS))
    named[1]["cases"]["decode_b8"]["primary_tok_s"] = 80.0
    rep, counts = _scan(_repo(tmp_path, named=named))
    assert len(rep) == 1
    assert "A167-rounds-identity" in rep[0]["check"]
    assert "round 2" in rep[0]["msg"]
    assert counts == [1, 2, 1]


def test_a_drifted_order_is_reported(tmp_path):
    named = json.loads(json.dumps(ROUNDS))
    named[0]["order"] = "AAAA"
    rep, counts = _scan(_repo(tmp_path, named=named))
    assert len(rep) == 1
    assert "order" in rep[0]["msg"]
    assert counts == [1, 2, 1]


def test_floating_point_noise_is_not_drift(tmp_path):
    named = json.loads(json.dumps(ROUNDS))
    named[0]["cases"]["decode_b8"]["primary_tok_s"] = 78.7 + 1e-12
    rep, counts = _scan(_repo(tmp_path, named=named))
    assert rep == []
    assert counts == [1, 2, 0]


def test_two_drifted_rounds_are_two_claims(tmp_path):
    named = json.loads(json.dumps(ROUNDS))
    named[0]["order"] = "AAAA"
    named[1]["start_order"] = "nobody"
    rep, counts = _scan(_repo(tmp_path, named=named))
    assert len(rep) == 1
    assert counts == [1, 2, 2]


def test_a_different_pass_count_is_skipped(tmp_path):
    named = json.loads(json.dumps(ROUNDS))[:1]
    rep, counts = _scan(_repo(tmp_path, named=named))
    assert rep == []
    assert counts == [1, 0, 0]


def test_a_non_dict_pass_is_skipped(tmp_path):
    named = json.loads(json.dumps(ROUNDS))
    named[1] = "round two"
    rep, counts = _scan(_repo(tmp_path, named=named))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_comparison_without_rounds_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, seen=_DROP))
    assert rep == []
    assert counts == [1, 0, 0]


def test_a_row_without_rounds_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, named=_DROP))
    assert rep == []
    assert counts == [1, 0, 0]


def test_the_finding_cites_the_rounds_list(tmp_path):
    named = json.loads(json.dumps(ROUNDS))
    named[0]["order"] = "AAAA"
    rep, _ = _scan(_repo(tmp_path, named=named))
    assert rep[0]["path"].endswith("comparison.json")
    assert rep[0]["line"]
