"""PERF_TREND.md must re-derive "accepted", not read the ledger row's claim.

A ledger row is a *claim*: ``record_ledger.py`` copies the gate's own ``passed``
flag into ``gates.G3_performance``, so ``decision`` can say "accepted" while the
evidence the row carries does not support it.  Everything else in the repo
re-derives the verdict with ``make_dashboard.accepted_cycle`` -- the dashboard
summary, the ``versions/vNNN`` chain and ``check_release_state`` -- but this
report keyed on the raw string, so it could publish a refused cycle as
"最近 accepted" and multiply it into its own cumulative chain (measured before
the fix: two synthetic rows gave "2 / 2 accepted" and 1.066x where
``load_cycles`` gave 1 accepted and 1.0324x).

Only the derivation changed; the rendered bytes on today's archive do not.
"""

from __future__ import annotations

import json

import pytest

from benchmarks import make_trend


def _row(run_id: str, created_at: str, *, decision: str, perf_index: float,
         gates=None, accuracy=None, failure_reasons=None, metrics=None) -> dict:
    """One ledger row shaped like ``record_ledger.py`` writes them."""
    return {
        "run_id": run_id,
        "created_at": created_at,
        "decision": decision,
        "perf_index": perf_index,
        "gates": gates if gates is not None else {
            "G1_tests": True, "G2_accuracy": True, "G3_performance": True,
            "G4_reproducibility": True,
        },
        "accuracy": accuracy if accuracy is not None else {"exact": 12, "total": 12, "passed": True},
        "failure_reasons": failure_reasons or [],
        "metrics": metrics if metrics is not None else {
            # The three gate cases, both sides present: ``load_cycles`` reads
            # the numbers from here (``cases`` in the ledger row is not a field
            # record_ledger writes).
            "decode_b1": {
                "baseline": {"primary_tok_s": 100.0},
                "candidate": {"primary_tok_s": 100.0 * perf_index},
                "ratio_tok_s": perf_index,
            },
            "decode_b8": {
                "baseline": {"primary_tok_s": 100.0},
                "candidate": {"primary_tok_s": 100.0 * perf_index},
                "ratio_tok_s": perf_index,
            },
            "prefill_512": {
                "baseline": {"ttft_p50_ms": 100.0},
                "candidate": {"ttft_p50_ms": 100.0},
                "ratio_ttft_base_over_candidate": 1.0,
            },
        },
    }


@pytest.fixture()
def trend(tmp_path, monkeypatch):
    ledger = tmp_path / "ledger"
    ledger.mkdir()
    results = tmp_path / "results"
    monkeypatch.setattr(make_trend, "LEDGER", ledger)
    return ledger, results


def _write(ledger, rows: list[dict]) -> None:
    for row in rows:
        (ledger / f"{row['run_id']}.json").write_text(json.dumps(row))


def _render(rows: list[dict], ledger, results) -> str:
    _write(ledger, rows)
    make_trend.main(results)
    return (results / "PERF_TREND.md").read_text()


def test_a_claimed_accept_that_the_predicate_rejects_is_not_published(trend):
    """The red case: decision says accepted, G2/accuracy/failure_reasons say no."""
    ledger, results = trend
    text = _render(
        [_row("999901", "2026-12-02T10:00:00", decision="rejected", perf_index=1.0),
         _row("999902", "2026-12-02T10:10:00", decision="accepted", perf_index=1.05,
              gates={"G1_tests": True, "G2_accuracy": False, "G3_performance": True,
                     "G4_reproducibility": True},
              accuracy={"exact": 11, "total": 12, "passed": False},
              failure_reasons=["accuracy 11/12"])],
        ledger, results,
    )
    # No cycle survives the predicate, so the report says so instead of
    # naming 999902 as the latest accepted cycle.
    assert "还没有 accepted 轮次" in text
    assert "最近 accepted" not in text
    assert "999902" in text  # still listed in the per-cycle table ...
    # ... labelled as a claim the canonical predicate refused.
    assert "accepted（canonical 判定不通过）" in text


def test_the_chain_matches_the_dashboard_chain(trend):
    """Two rows, one genuinely accepted: the trend chain is the canonical chain."""
    ledger, results = trend
    text = _render(
        [_row("999903", "2026-12-02T10:00:00", decision="rejected", perf_index=1.0),
         _row("999904", "2026-12-02T10:10:00", decision="accepted", perf_index=1.032)],
        ledger, results,
    )
    from benchmarks.make_dashboard import load_cycles

    canonical = load_cycles(ledger)
    assert [c["run_id"] for c in canonical if c["accepted"]] == ["999904"]
    assert f"**{canonical[-1]['cumulative']:.3f}×**" in text
    assert "accepted / 总轮次：**1 / 2**" in text


def test_the_real_archive_is_unchanged():
    """Guard: on the committed ledger the canonical verdict is the claim."""
    from benchmarks.make_dashboard import load_cycles

    entries = make_trend.load()
    canonical = {c["run_id"]: c["accepted"] for c in load_cycles(make_trend.LEDGER)}
    assert len(entries) == len(canonical) > 200
    for entry in entries:
        assert entry["_accepted"] == canonical[entry["run_id"]]


def test_the_anchor_names_the_row_and_date_it_was_measured_on(trend):
    """``最新`` must not imply today: the trio is the last accepted row's.

    The anchor is rebuilt from ``accepted[-1]`` on every render and the page is
    byte-compared by ``prelease_publish``, so a stale value cannot appear
    silently -- but an unlabelled ``最新`` lets a reader take a 16-day-old
    candidate for the box's current level.  The label is the fix, not the
    number: the archive controls only the within-cycle ABBA ratio.
    """
    ledger, results = trend
    text = _render([_row("999003", "2026-12-03T11:00:00", decision="accepted",
                         perf_index=1.10)], ledger, results)
    assert "最新 B1" in text
    # "最新 B1" must stay contiguous: A23 triggers on it (check_evidence.py).
    assert "（最后一条 accepted：`999003` · 2026-12-03）" in text
