"""A161: a gate writes its verdict before it certifies the run."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

VERDICT = "2026-12-03T00:11:23+0800"
START = "2026-12-03T00:14:49+0800"
REPO = Path(__file__).resolve().parents[1]


def _repo(tmp_path, verdict=VERDICT, start=START, part=11.6, sub="repo"):
    repo = tmp_path / sub
    ledger = repo / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    g = repo / "benchmarks" / "results" / "gates" / "001001"
    g.mkdir(parents=True)
    data = {"kind": "gate_comparison", "run_id": "001001", "passed": False}
    if verdict is not _DROP:
        data["created_at"] = verdict
    accuracy = {}
    if start is not _DROP:
        accuracy["started_at"] = start
    if part is not _DROP:
        accuracy["duration_s"] = part
    if accuracy:
        data["accuracy"] = accuracy
    (g / "comparison.json").write_text(json.dumps(data), encoding="utf-8")
    return repo


class _Drop(object):
    pass


_DROP = _Drop()


def _scan(repo):
    rep, counts = [], []
    ce.check_gate_clock_order(rep, [str(repo / "benchmarks" / "ledger")], counts)
    return rep, counts


def test_a_pass_started_after_the_verdict_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 2, 0, 0]


def test_a_pass_started_at_the_verdict_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, start=VERDICT))
    assert rep == []
    assert counts == [1, 2, 0, 0]


def test_a_pass_started_before_the_verdict_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, start="2026-12-03T00:09:00+0800"))
    assert len(rep) == 1
    assert "A161-gate-clock-order" in rep[0]["check"]
    assert VERDICT in rep[0]["msg"]
    assert counts == [1, 1, 1, 0]


def test_a_negative_pass_duration_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, part=-5.0))
    assert rep == []
    assert counts == [1, 1, 0, 0]


def test_a_zero_pass_duration_is_clean(tmp_path):
    rep, counts = _scan(_repo(tmp_path, part=0.0))
    assert rep == []
    assert counts == [1, 2, 0, 0]


def test_a_gate_without_a_verdict_clock_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, verdict=_DROP))
    assert rep == []
    assert counts == [1, 0, 0, 0]


def test_a_gate_without_an_accuracy_block_is_skipped(tmp_path):
    rep, counts = _scan(_repo(tmp_path, start=_DROP, part=_DROP))
    assert rep == []
    assert counts == [1, 0, 0, 0]


def test_an_unparseable_pass_stamp_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, start="not-a-time"))
    assert len(rep) == 1
    assert "A161-gate-clock-order" in rep[0]["check"]
    assert "not-a-time" in rep[0]["msg"]
    assert "started_at" in rep[0]["msg"]
    assert rep[0]["path"].endswith("comparison.json")
    assert rep[0]["line"]
    assert counts == [1, 0, 0, 1]


def test_an_unparseable_verdict_stamp_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, verdict="23/11/2026 12:00"))
    assert len(rep) == 1
    assert "23/11/2026 12:00" in rep[0]["msg"]
    assert "created_at" in rep[0]["msg"]
    assert counts == [1, 0, 0, 1]


def test_a_non_string_stamp_is_reported(tmp_path):
    rep, counts = _scan(_repo(tmp_path, start=1780000000))
    assert len(rep) == 1
    assert "1780000000" in rep[0]["msg"]
    assert counts == [1, 0, 0, 1]


def test_both_stamps_unparseable_are_reported_once(tmp_path):
    rep, counts = _scan(_repo(tmp_path, verdict="junk-a", start="junk-b"))
    assert len(rep) == 1
    assert "junk-a" in rep[0]["msg"] and "junk-b" in rep[0]["msg"]
    assert "created_at" in rep[0]["msg"] and "started_at" in rep[0]["msg"]
    assert counts == [1, 0, 0, 1]


def test_a_blank_stamp_is_treated_as_absent(tmp_path):
    rep, counts = _scan(_repo(tmp_path, start="   "))
    assert rep == []
    assert counts == [1, 0, 0, 0]


def test_the_archive_census_holds(tmp_path):
    """The arm still reads the whole archive and still accuses none of it."""
    rep, counts = [], []
    ce.check_gate_clock_order(rep, [str(REPO / "benchmarks" / "ledger")], counts)
    assert counts[0] >= 50, counts
    assert counts[1] >= counts[0], counts
    assert counts[2] == 0, [r["msg"] for r in rep]
    assert counts[3] == 0, [r["msg"] for r in rep]
    assert rep == []


def test_the_finding_cites_the_verdict_clock(tmp_path):
    rep, _ = _scan(_repo(tmp_path, start="2026-12-03T00:09:00+0800"))
    assert rep[0]["path"].endswith("comparison.json")
    assert rep[0]["line"]
