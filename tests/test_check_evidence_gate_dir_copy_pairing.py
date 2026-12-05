"""A169: a gate directory states its verdict twice and the two copies never met."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

BLOCK = {
    "cycle": "001001",
    "run_id": "001001",
    "branch": "bench-dev-improved-001001-agent1",
    "base_sha": "abc1234",
    "decision": "rejected",
    "kind": "no_gate",
    "passed": False,
    "perf_index": 1.0,
    "b8_tok_s": 78.76,
    "approved_proposal": "001001-some-claim",
    "one_variable": "one variable: the claim a bundle makes twice is now compared.",
    "main_touched": False,
    "failure_reasons": [],
    "proposals": {"approved": "001001-some-claim", "filed": ["001001-some-claim"]},
}


class _Drop(object):
    pass


_DROP = _Drop()


def _block(changes=None):
    block = json.loads(json.dumps(BLOCK))
    for field, value in (changes or {}).items():
        block[field] = value
    return block


def _repo(tmp_path, side=None, other=None):
    repo = tmp_path / "repo"
    (repo / "benchmarks" / "ledger").mkdir(parents=True)
    g = repo / "benchmarks" / "results" / "gates" / "001001"
    g.mkdir(parents=True)
    mine = _block() if side is None else side
    theirs = _block() if other is None else other
    (g / "no_gate.json").write_text(json.dumps(mine), encoding="utf-8")
    if theirs is not _DROP:
        (g / "proposals_decision.json").write_text(json.dumps(theirs), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_gate_dir_copy_pairing(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_identical_decision_blocks_are_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 14, 0]


def test_a_drifted_perf_index_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, other=_block({"perf_index": 1.03})))
    assert len(rep) == 1
    assert "A169-gate-dir-copy-pairing" in rep[0]["check"]
    assert "perf_index" in rep[0]["msg"]
    assert counts == [1, 14, 1]


def test_a_drifted_decision_word_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, other=_block({"decision": "accepted"})))
    assert len(rep) == 1
    assert "decision" in rep[0]["msg"]
    assert counts == [1, 14, 1]


def test_a_drifted_failure_reason_list_is_compared_whole(tmp_path):
    rep, counts = _scan(_repo(tmp_path, other=_block({"failure_reasons": ["perf_index"]})))
    assert len(rep) == 1
    assert "failure_reasons" in rep[0]["msg"]
    assert counts == [1, 14, 1]


def test_a_drifted_proposals_record_is_reported(tmp_path):
    other = _block({"proposals": {"approved": "001001-other", "filed": ["001001-other"]}})
    rep, counts = _scan(_repo(tmp_path, other=other))
    assert len(rep) == 1
    assert "proposals" in rep[0]["msg"]
    assert counts == [1, 14, 1]


def test_a_zero_perf_index_drift_is_tolerated(tmp_path):
    rep, counts = _scan(_repo(tmp_path, other=_block({"perf_index": 1.0 + 1e-12})))
    assert rep == []
    assert counts == [1, 14, 0]


def test_several_drifted_fields_are_one_finding(tmp_path):
    other = _block({"perf_index": 1.03, "b8_tok_s": 80.0})
    rep, counts = _scan(_repo(tmp_path, other=other))
    assert len(rep) == 1
    assert counts == [1, 14, 2]


def test_a_field_only_one_copy_records_is_not_a_claim(tmp_path):
    other = _block()
    other.pop("run_id", None)
    rep, counts = _scan(_repo(tmp_path, other=other))
    assert rep == []
    assert counts == [1, 13, 0]


def test_a_field_recorded_as_null_is_not_a_claim(tmp_path):
    rep, counts = _scan(_repo(tmp_path, other=_block({"approved_proposal": None})))
    assert rep == []
    assert counts == [1, 13, 0]


def test_a_directory_with_one_file_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, other=_DROP))
    assert rep == []
    assert counts == [0, 0, 0]


def test_the_finding_cites_the_gate_artifact(tmp_path):
    rep, _ = _scan(_repo(tmp_path, other=_block({"decision": "accepted"})))
    assert rep[0]["path"].endswith("no_gate.json")
    assert rep[0]["line"]
