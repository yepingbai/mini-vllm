"""Unit tests for the optimization-cycle tooling (no model load, no git writes)."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from benchmarks import make_trend
from scripts import cycle_guard, run_gate


def test_median_and_cv_ignore_missing_values():
    assert run_gate.median([3.0, None, 1.0, 2.0]) == 2.0
    assert run_gate.median([None]) is None
    assert run_gate.cv([2.0]) is None
    assert run_gate.cv([1.0, 3.0]) == pytest.approx(0.5)
    assert run_gate.cv([0.0, 0.0]) is None


def test_collect_pools_repetitions_from_every_process():
    reps = [
        {"out_tok_s": 5.0, "ttft_p50_ms": 200.0},
        {"out_tok_s": 5.2, "ttft_p50_ms": 210.0},
        {"out_tok_s": 5.4, "ttft_p50_ms": 220.0},
        {"out_tok_s": None, "ttft_p50_ms": None},
    ]
    got = run_gate.collect(reps)
    assert got["out_tok_s"] == pytest.approx(5.2)
    assert got["primary_tok_s"] == pytest.approx(5.2)  # falls back to out_tok_s
    assert got["primary_tok_s_values"] == [5.0, 5.2, 5.4]
    assert got["ttft_p50_ms"] == pytest.approx(210.0)
    assert got["primary_tok_s_cv"] is not None


def test_ratio_rejects_zero_and_missing():
    assert run_gate.ratio(2.0, 1.0) == 2.0
    assert run_gate.ratio(None, 1.0) is None
    assert run_gate.ratio(1.0, 0.0) is None


def test_cycle_guard_acquire_is_exclusive_and_recovers_stale(tmp_path, monkeypatch):
    state = tmp_path / "state"
    lock = state / "cycle.lock"
    monkeypatch.setattr(cycle_guard, "STATE", state)
    monkeypatch.setattr(cycle_guard, "LOCK", lock)
    monkeypatch.setattr(cycle_guard, "OWNER", lock / "owner.json")

    ok, owner = cycle_guard.acquire(ttl_min=30)
    assert ok and owner is None
    assert lock.is_dir()

    ok, _ = cycle_guard.acquire(ttl_min=30)
    assert not ok

    # Age the lock past the TTL: it must be moved aside atomically and replaced.
    old = time.time() - 31 * 60
    os.utime(lock, (old, old))
    ok, _ = cycle_guard.acquire(ttl_min=30)
    assert ok
    assert lock.is_dir()
    cycle_guard.release_lock()
    assert not lock.exists()


def test_trend_keeps_rejected_cycles_and_chains_only_accepted(tmp_path, monkeypatch):
    ledger = tmp_path / "ledger"
    results = tmp_path / "results"
    ledger.mkdir()
    monkeypatch.setattr(make_trend, "LEDGER", ledger)
    monkeypatch.setattr(make_trend, "RESULTS", results)
    monkeypatch.setattr(make_trend, "FIGS", results / "figs")

    def entry(run_id, decision, index, b1):
        return {
            "run_id": run_id,
            "created_at": "2026-11-30T11:30:00+0800",
            "decision": decision,
            "perf_index": index,
            "reason": "unit test | reason",
            # A real row carries the gate verdicts and the accuracy verdict
            # because record_ledger copies them from comparison.json; the trend
            # now re-derives "accepted" with the canonical predicate
            # (make_dashboard.accepted_cycle), so a fixture without them would
            # be describing a row the dashboard and the version chain already
            # refuse.  The assertion below is unchanged.
            "gates": {
                "G1_tests": True,
                "G2_accuracy": True,
                "G3_performance": True,
                "G4_reproducibility": True,
            },
            "accuracy": {"exact": 12, "total": 12, "passed": True},
            "metrics": {
                "decode_b1": {
                    "baseline": {"out_tok_s": 5.0},
                    "candidate": {"out_tok_s": b1},
                },
                "decode_b8": {
                    "baseline": {"out_tok_s": 18.0},
                    "candidate": {"out_tok_s": 18.0 * index},
                },
                "prefill_512": {
                    "baseline": {"ttft_p50_ms": 1100.0},
                    "candidate": {"ttft_p50_ms": 1100.0 / index},
                },
            },
        }

    for run_id, decision, index, b1 in (
        ("a", "accepted", 1.05, 5.25),
        ("b", "rejected", 1.01, 5.05),
        # "c" says accepted but sits below the 1.03 release bar, so it must not
        # chain; "d" is accepted and clears the bar, so the chain is 1.05*1.04.
        ("c", "accepted", 1.02, 5.1),
        ("d", "accepted", 1.04, 5.2),
    ):
        (ledger / f"{run_id}.json").write_text(json.dumps(entry(run_id, decision, index, b1)))

    make_trend.main()
    text = (results / "PERF_TREND.md").read_text()
    assert "`a`" in text and "`b`" in text and "`c`" in text
    assert "rejected" in text
    assert "1.092" in text  # 1.05 * 1.04: only accepted rows that also clear 1.03
    assert "1.071" not in text  # would be 1.05 * 1.02, i.e. a below-bar row chaining
    assert (results / "figs" / "perf_trend.svg").stat().st_size > 0
    assert (results / "figs" / "perf_abs.svg").stat().st_size > 0
    assert "unit test \\| reason" in text
