"""Regression tests: G4-FLOOR-1, a gate verdict must not rest on one sample.

``cv()`` needs two finite positive values, so it returns ``None`` for a single
surviving sample (``run_gate.py:113-118``).  ``run_gate.collect`` still reports
that single value as ``primary_tok_s``, and ``decide`` only inspected CVs that
were *not* ``None`` -- so a case whose repetitions all stalled except one sailed
through every threshold: the median *is* the fused sample, the CV is silently
absent, and ``perf_index`` is computed from it.  A stalled repetition is not
even counted as corrupt, because ``sample_failure_reasons`` skips a ``None``
sample field by design (that rule is unchanged: ``None`` also means "not
measurable here", e.g. decode throughput on prefill_512).

These tests are synthetic: no model, no server, no git, no real gate run.
Both go through ``collect``/``decide``, never through a hand-built metrics dict,
so the ``samples`` field they assert on is the one production actually records.
"""

from __future__ import annotations

import pytest

from scripts import run_gate

CASES = run_gate.CASES
RATIO_KEY = {
    "decode_b8": "ratio_tok_s",
    "decode_b1": "ratio_tok_s",
    "prefill_512": "ratio_ttft_base_over_candidate",
}
STALLED = {"out_tok_s": None, "decode_tok_s": None, "ttft_p50_ms": None}


def _args(**overrides) -> object:
    base = dict(max_cv=0.08, sentinel_max_cv=0.20, sentinel_min_ratio=0.90,
                min_perf_index=1.03, min_samples=2, no_consistency=False, rounds=4)
    base.update(overrides)
    return type("A", (), base)()


def _rep(decode: float = 5.5, out: float = 5.75, ttft: float | None = 430.0) -> dict:
    return {"out_tok_s": out, "decode_tok_s": decode, "ttft_p50_ms": ttft}


def _raw(base: list[dict], cand: list[dict]) -> dict:
    return {"baseline": {c: [dict(r) for r in base] for c in CASES},
            "candidate": {c: [dict(r) for r in cand] for c in CASES}}


def _metrics_from_raw(raw: dict) -> dict:
    """The assembly ``main()`` performs at ``run_gate.py:448-454``, but pure."""
    metrics = {}
    for case in CASES:
        base = run_gate.collect(raw["baseline"][case])
        cand = run_gate.collect(raw["candidate"][case])
        metrics[case] = {"baseline": base, "candidate": cand,
                         RATIO_KEY[case]: run_gate.case_ratio(case, base, cand)}
    return metrics


# --------------------------------------------------------------------------- #
# (a) one surviving sample out of eight: the gate must refuse the run
# --------------------------------------------------------------------------- #


def test_one_surviving_sample_cannot_carry_a_passing_gate():
    # 7 stalled repetitions + 1 healthy one, on a byte-identical-looking run:
    # candidate 8.7 vs baseline 5.5 tok/s => ratio 1.58, perf_index ~1.58.
    raw = _raw([_rep() for _ in range(8)],
               [dict(STALLED) for _ in range(7)] + [_rep(decode=8.7, out=9.1, ttft=272.0)])

    # The pre-existing rule is untouched and the stall is still not "corrupt":
    # a None field means "not measurable", which is also how prefill_512
    # legitimately reports no decode throughput.
    assert run_gate.sample_failure_reasons(raw) == []

    metrics = _metrics_from_raw(raw)
    for case in CASES:
        assert metrics[case]["candidate"]["samples"] == 1
        assert metrics[case]["candidate"]["primary_tok_s_cv"] is None

    index, reasons = run_gate.decide(metrics, [], _args(), set())
    # The estimator still computes the same number; the verdict refuses it.
    assert index == pytest.approx(1.5815, abs=1e-3)
    for case in CASES:
        assert f"{case}.candidate.insufficient_samples=1<2" in reasons
        assert f"{case}.candidate.primary_tok_s_cv_missing" in reasons
        assert f"{case}.candidate.ttft_cv_missing" in reasons
    assert run_gate.verdict(reasons) is False

    # A sentinel declaration (the documented carve-out for provably untouched
    # cases) relaxes thresholds only, not the sample floor: the case still
    # reports its CV, but the sentinel band applies instead of failing here.
    _, sentinel_reasons = run_gate.decide(metrics, [], _args(), set(CASES))
    assert not any("insufficient_samples" in r for r in sentinel_reasons)


# --------------------------------------------------------------------------- #
# (b) a CV that cannot be computed must fail even with enough samples
# --------------------------------------------------------------------------- #


def test_uncomputable_cv_fails_even_when_samples_are_sufficient():
    # 3 usable decode samples per side, but only 1 usable TTFT each: the
    # throughput CV is real (0.0) while the TTFT CV does not exist.  A missing
    # TTFT is a None field, so sample_failure_reasons stays silent by design.
    base = [_rep(ttft=430.0), _rep(ttft=None, decode=5.6), _rep(ttft=None, decode=5.4)]
    cand = [_rep(decode=8.7, ttft=272.0), _rep(decode=8.8, ttft=None), _rep(decode=8.6, ttft=None)]
    raw = _raw(base, cand)
    assert run_gate.sample_failure_reasons(raw) == []

    metrics = _metrics_from_raw(raw)
    for case in CASES:
        assert metrics[case]["candidate"]["samples"] == 3      # floor satisfied
        assert metrics[case]["candidate"]["ttft_cv"] is None   # but no CV exists

    _, reasons = run_gate.decide(metrics, [], _args(), set())
    for case in CASES:
        for side in ("baseline", "candidate"):
            assert f"{case}.{side}.ttft_cv_missing" in reasons
            assert not any(f"{case}.{side}.insufficient_samples" in r for r in reasons)
    assert run_gate.verdict(reasons) is False


def test_a_gate_cannot_certify_a_run_with_no_complete_round():
    """The 4-round consistency rule must not be vacuous.

    A round carries a ``perf_index`` only when all three of its case ratios are
    finite.  When every round lost one case the list of round indices was empty,
    ``if values and median(values) <= 1.0`` short-circuited, and the pooled
    ratios alone could pass the gate -- so the run was certified without a
    single complete ABBA round.
    """
    raw = _raw([_rep()] * 2, [_rep(decode=5.5 * 1.05, out=5.75 * 1.05)] * 2)
    metrics = _metrics_from_raw(raw)
    args = _args()

    incomplete = [{"perf_index": None} for _ in range(args.rounds)]
    perf_index, reasons = run_gate.decide(metrics, incomplete, args, set())
    assert perf_index is not None and perf_index >= 1.03, perf_index
    assert any(r.startswith("rounds_incomplete:0/4") for r in reasons), reasons

    # a partial run fails too: 3 of 4 rounds is not the advertised 4-round gate
    partial = [{"perf_index": 1.06}, {"perf_index": 1.06}, {"perf_index": 1.06}, {}]
    _, reasons = run_gate.decide(metrics, partial, args, set())
    assert any(r.startswith("rounds_incomplete:3/4") for r in reasons), reasons

    # complete and consistent still passes, and --no-consistency still opts out
    complete = [{"perf_index": 1.06} for _ in range(args.rounds)]
    assert run_gate.decide(metrics, complete, args, set())[1] == []
    assert run_gate.decide(metrics, incomplete, _args(no_consistency=True), set())[1] == []


def test_a_decode_case_cannot_be_judged_on_prefill_inclusive_throughput():
    """The decode metric's identity is part of the verdict.

    ``collect`` picks ``primary = decode_values or out_values``.  That fallback
    exists for prefill_512, which has no decode phase; on a decode case it swaps
    in TTFT-inclusive throughput, and when only the candidate side lost decode
    the ratio becomes candidate ``out_tok_s`` over baseline ``decode_tok_s`` --
    an invented 1.64x win that clears every threshold with no failure reason.
    """
    complete = [{"perf_index": 1.06} for _ in range(4)]
    healthy = _raw([_rep()] * 2, [_rep(decode=5.5 * 1.05, out=5.75 * 1.05)] * 2)
    assert run_gate.decide(_metrics_from_raw(healthy), complete, _args(), set())[1] == []

    # candidate lost decode sampling but kept its (higher) TTFT-inclusive rate
    no_decode = {"out_tok_s": 5.75 * 1.64, "decode_tok_s": None, "ttft_p50_ms": 430.0}
    stalled = _raw([_rep()] * 2, [no_decode] * 2)
    metrics = _metrics_from_raw(stalled)
    # The substitution really happened: primary is the out_tok_s median...
    assert metrics["decode_b1"]["candidate"]["primary_tok_s"] == pytest.approx(5.75 * 1.64)
    assert metrics["decode_b1"]["candidate"]["decode_tok_s"] is None
    assert metrics["decode_b1"]["ratio_tok_s"] == pytest.approx(5.75 * 1.64 / 5.5)

    perf_index, reasons = run_gate.decide(metrics, complete, _args(), set())
    assert perf_index is not None and perf_index > 1.3  # reads as a big win
    assert reasons == [
        "primary_metric_missing:decode_b1.candidate.decode_tok_s",
        "primary_metric_missing:decode_b8.candidate.decode_tok_s",
    ]
    assert run_gate.verdict(reasons) is False

    # prefill_512 legitimately has no decode throughput and must stay exempt,
    # and a healthy run is untouched.
    assert not any("prefill_512" in r for r in reasons)
    assert run_gate.decide(_metrics_from_raw(healthy), complete, _args(), set())[0] is not None
