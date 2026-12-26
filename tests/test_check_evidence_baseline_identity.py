"""A163: the baseline a comparison measured is the baseline its row names."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

BASE = {
    "ref": "prerelease",
    "sha": "b" * 40,
    "worktree": "/tmp/mini-vllm-baseline-0ya5ioab",
}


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
        data["baseline"] = dict(BASE) if seen is None else seen
    record = {"kind": "gate", "run_id": "001001", "decision": "rejected"}
    if named is not _DROP:
        record["baseline"] = dict(BASE) if named is None else named
    (g / "comparison.json").write_text(json.dumps(data), encoding="utf-8")
    if row:
        (ledger / "001001.json").write_text(json.dumps(record), encoding="utf-8")
    return repo


def _scan(repo):
    rep, counts = [], []
    ce.check_baseline_identity(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_agreeing_baselines_are_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 3, 0]


def test_a_drifted_ref_is_reported(tmp_path):
    named = dict(BASE, ref="main")
    rep, counts = _scan(_repo(tmp_path, named=named))
    assert len(rep) == 1
    assert "A163-baseline-identity" in rep[0]["check"]
    assert "prerelease" in rep[0]["msg"]
    assert counts == [1, 3, 1]


def test_a_drifted_sha_is_reported(tmp_path):
    seen = dict(BASE, sha="c" * 40)
    rep, counts = _scan(_repo(tmp_path, seen=seen))
    assert len(rep) == 1
    assert counts == [1, 3, 1]


def test_a_drifted_worktree_is_reported(tmp_path):
    named = dict(BASE, worktree="/tmp/mini-vllm-baseline-zzz999")
    rep, counts = _scan(_repo(tmp_path, named=named))
    assert len(rep) == 1
    assert "zzz999" in rep[0]["msg"]
    assert counts == [1, 3, 1]


def test_two_drifted_fields_are_two_findings(tmp_path):
    named = dict(BASE, ref="main", worktree="/tmp/elsewhere")
    rep, counts = _scan(_repo(tmp_path, named=named))
    assert len(rep) == 2
    assert counts == [1, 3, 2]


def test_surrounding_space_is_not_drift(tmp_path):
    seen = dict(BASE, ref=" prerelease ")
    rep, counts = _scan(_repo(tmp_path, seen=seen, named=dict(BASE, ref="prerelease\n")))
    assert rep == []
    assert counts == [1, 3, 0]


def test_a_comparison_without_a_baseline_block_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, seen=_DROP))
    assert rep == []
    assert counts == [1, 0, 0]


def test_a_row_without_a_baseline_block_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, named=_DROP))
    assert rep == []
    assert counts == [1, 0, 0]


def test_a_gate_without_a_ledger_row_is_not_counted(tmp_path):
    rep, counts = _scan(_repo(tmp_path, row=False))
    assert rep == []
    assert counts == [0, 0, 0]


def test_the_finding_cites_the_baseline_block(tmp_path):
    rep, _ = _scan(_repo(tmp_path, named=dict(BASE, ref="main")))
    assert rep[0]["path"].endswith("comparison.json")
    assert rep[0]["line"]
