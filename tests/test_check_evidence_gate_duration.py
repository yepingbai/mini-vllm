"""A160: a gate may not record an accuracy pass longer than the gate itself."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


def _repo(tmp_path, total=120.0, part=6.0, sub="repo"):
    repo = tmp_path / sub
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    g = repo / "benchmarks" / "results" / "gates" / "001001"
    g.mkdir(parents=True)
    data = {"kind": "gate_comparison", "run_id": "001001", "passed": False}
    if total is not _DROP:
        data["duration_s"] = total
    if part is not _DROP:
        data["accuracy"] = {} if part is _NOACC else {"duration_s": part}
    (g / "comparison.json").write_text(json.dumps(data), encoding="utf-8")
    return repo


class _Drop(object):
    pass


_DROP = _Drop()
_NOACC = object()


def _scan(repo):
    rep, counts = [], []
    ce.check_gate_duration_containment(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_contained_pass_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_pass_equal_to_the_gate_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, total=120.0, part=120.0))
    assert rep == []
    assert counts == [1, 1, 0]


def test_a_pass_longer_than_the_gate_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, total=120.0, part=180.0))
    assert len(rep) == 1
    assert "A160-gate-duration-containment" in rep[0]["check"]
    assert "180.0" in rep[0]["msg"] and "120.0" in rep[0]["msg"]
    assert counts == [1, 1, 1]


def test_a_zero_gate_clock_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, total=0.0, part=6.0))
    assert len(rep) == 1
    assert "positive" in rep[0]["msg"]
    assert counts[2] == 1


def test_a_negative_pass_clock_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, total=120.0, part=-1.0))
    assert len(rep) == 1
    assert counts[2] == 1


def test_a_gate_without_an_accuracy_copy_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, part=_DROP))
    assert rep == []
    assert counts == [1, 0, 0]


def test_an_accuracy_block_without_a_clock_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, part=_NOACC))
    assert rep == []
    assert counts == [1, 0, 0]


def test_a_gate_without_its_own_clock_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, total=_DROP))
    assert rep == []
    assert counts == [1, 0, 0]


def test_the_finding_cites_the_duration_field(tmp_path):
    rep, _ = _scan(_repo(tmp_path, total=120.0, part=180.0))
    assert rep[0]["path"].endswith("comparison.json")
    assert rep[0]["line"]
