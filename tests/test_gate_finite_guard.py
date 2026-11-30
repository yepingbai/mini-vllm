"""Regression tests: a non-finite gate sample must FAIL, never pass silently.

Cycle 115006 found the measurement-integrity defect: ``scripts/run_gate.py``
filtered collected samples with ``is not None`` only, so a NaN or +Inf
latency/throughput reached ``statistics.median``.  Every threshold comparison in
the verdict is False for NaN (``value > limit``, ``value < floor``,
``perf_index < min_perf_index``), so a NaN run produced
``failure_reasons == []`` and ``passed == True``.  ``benchmarks/bench_gate.py``
already dropped non-finite values (its ``median``/``cv``), so the two layers
disagreed about what such a sample means.

These tests are synthetic: no model, no server, no git, no real gate run.
``_legacy_decide`` is a verbatim copy of the pre-patch verdict logic
(HEAD 07ce192, scripts/run_gate.py:336-376) and exists only to prove that the
guard is a strict tightening: every all-finite run with a complete round set
must produce byte-identical ``passed``/``failure_reasons``.  (An *incomplete*
round list is the one deliberate divergence: since cycle 220003 it is a hard
``rounds_incomplete`` failure, because a gate with no finished round cannot
certify anything.)
"""

from __future__ import annotations

import math
import statistics
from types import SimpleNamespace

import pytest

from scripts import run_gate

CASES = run_gate.CASES
RATIO_KEY = {
    "decode_b8": "ratio_tok_s",
    "decode_b1": "ratio_tok_s",
    "prefill_512": "ratio_ttft_base_over_candidate",
}


# --------------------------------------------------------------------------- #
# Synthetic inputs
# --------------------------------------------------------------------------- #


def _args(**overrides) -> SimpleNamespace:
    base = dict(
        max_cv=0.08,
        sentinel_max_cv=0.20,
        sentinel_min_ratio=0.90,
        min_perf_index=1.03,
        min_samples=2,  # G4-FLOOR-1: a CV needs >=2 samples to be a measurement
        no_consistency=False,
        rounds=4,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def _rep(out: float = 100.0, decode: float = 100.0, ttft: float = 200.0) -> dict:
    return {"out_tok_s": out, "decode_tok_s": decode, "ttft_p50_ms": ttft}


def _raw(baseline: list[dict], candidate: list[dict]) -> dict:
    return {
        "baseline": {case: [dict(r) for r in baseline] for case in CASES},
        "candidate": {case: [dict(r) for r in candidate] for case in CASES},
    }


def _metrics_from_raw(raw: dict) -> dict:
    """The assembly main() does at HEAD :313-319, but pure."""
    metrics = {}
    for case in CASES:
        base = run_gate.collect(raw["baseline"][case])
        cand = run_gate.collect(raw["candidate"][case])
        metrics[case] = {
            "baseline": base,
            "candidate": cand,
            RATIO_KEY[case]: run_gate.case_ratio(case, base, cand),
        }
    return metrics


def _rounds(perf_index: float = 1.05, count: int = 4) -> list[dict]:
    """A *complete* round set, all above the consistency floor.

    Cycle 220003 made an incomplete round list a hard failure
    (``rounds_incomplete:<n>/<rounds>``), so a parity fixture must supply
    ``args.rounds`` finite rounds or the new rule — not the defect under test —
    would be the reason it fails.  Deliberately incomplete round lists are
    exercised in ``tests/test_gate_min_samples.py``.
    """
    return [{"perf_index": perf_index} for _ in range(count)]


def _metrics(ratios: tuple, cvs: tuple[float, float] = (0.01, 0.01)) -> dict:
    """Ratios are (decode_b8, decode_b1, prefill_512); cvs are (baseline, candidate)."""
    base_cv, cand_cv = cvs
    metrics = {}
    for case, ratio in zip(CASES, ratios):
        metrics[case] = {
            "baseline": {"primary_tok_s_cv": base_cv, "ttft_cv": base_cv, "samples": 8},
            "candidate": {"primary_tok_s_cv": cand_cv, "ttft_cv": cand_cv, "samples": 8},
            RATIO_KEY[case]: ratio,
        }
    return metrics


# --------------------------------------------------------------------------- #
# Pre-patch verdict logic, copied verbatim from HEAD 07ce192 :336-376
# --------------------------------------------------------------------------- #


def _legacy_decide(metrics: dict, rounds: list[dict], args, sentinel_cases) -> tuple:
    failure_reasons: list[str] = []
    for case, item in metrics.items():
        limit = args.sentinel_max_cv if case in sentinel_cases else args.max_cv
        for side in ("baseline", "candidate"):
            for key in ("primary_tok_s_cv", "ttft_cv"):
                value = item[side].get(key)
                if value is not None and value > limit:
                    failure_reasons.append(f"{case}.{side}.{key}={value:.3f}>{limit}")

    ratios = {
        "decode_b1": metrics["decode_b1"].get("ratio_tok_s"),
        "decode_b8": metrics["decode_b8"].get("ratio_tok_s"),
        "prefill_512": metrics["prefill_512"].get("ratio_ttft_base_over_candidate"),
    }
    floors = {"decode_b1": 0.98, "decode_b8": 0.98, "prefill_512": 0.95}
    for case, value in ratios.items():
        floor = args.sentinel_min_ratio if case in sentinel_cases else floors[case]
        if value is not None and value < floor:
            failure_reasons.append(f"{case}_regressed:{value:.3f}")
    r_b1, r_b8, r_pre = ratios["decode_b1"], ratios["decode_b8"], ratios["prefill_512"]

    perf_index = None
    if r_b1 and r_b8 and r_pre:
        perf_index = (r_b1 * r_b8 * r_pre) ** (1.0 / 3.0)
        if perf_index < args.min_perf_index:
            failure_reasons.append(f"perf_index={perf_index:.3f}<{args.min_perf_index}")
    else:
        failure_reasons.append("missing_metric")

    if not args.no_consistency and args.rounds > 1:
        values = [r.get("perf_index") for r in rounds if r.get("perf_index") is not None]
        if values and statistics.median(values) <= 1.0:
            failure_reasons.append(
                "rounds_not_consistent:" + ",".join(f"{v:.3f}" for v in values)
            )
    return perf_index, failure_reasons


# --------------------------------------------------------------------------- #
# (a) NaN sample: hard failure naming case, side, field and sample index
# --------------------------------------------------------------------------- #


def test_nan_sample_is_a_hard_failure():
    raw = _raw([_rep()] * 3, [_rep(), _rep(decode=float("nan")), _rep()])

    reasons = run_gate.sample_failure_reasons(raw)
    assert reasons == [
        "unusable_sample:decode_b8.candidate.decode_tok_s_1=nan",
        "unusable_sample:decode_b1.candidate.decode_tok_s_1=nan",
        "unusable_sample:prefill_512.candidate.decode_tok_s_1=nan",
    ]

    metrics = _metrics_from_raw(raw)
    # The NaN never reaches the estimator any more.
    for case in CASES:
        assert math.isfinite(metrics[case]["candidate"]["primary_tok_s"])
        assert math.isfinite(metrics[case]["candidate"]["ttft_p50_ms"])

    _, gate_reasons = run_gate.decide(metrics, _rounds(), _args(), set())
    assert run_gate.verdict(reasons + gate_reasons) is False


def test_nan_perf_index_would_have_passed_the_old_verdict():
    """The defect itself: NaN defeats every threshold comparison."""
    nan = float("nan")
    # A NaN survives an `is not None` filter and statistics.median keeps it.
    assert math.isnan(statistics.median([100.0, nan, 100.0]))

    metrics = _metrics((1.05, 1.05, 1.05))
    _, legacy_reasons = _legacy_decide(metrics, _rounds(), _args(), set())
    assert legacy_reasons == []
    assert run_gate.verdict(legacy_reasons) is True

    metrics["decode_b1"]["ratio_tok_s"] = nan  # what a NaN sample used to yield
    legacy_index, legacy_reasons = _legacy_decide(metrics, _rounds(), _args(), set())
    assert math.isnan(legacy_index)
    assert legacy_reasons == []  # every comparison is False for NaN
    assert (legacy_index < 1.03) is False

    index, reasons = run_gate.decide(metrics, _rounds(), _args(), set())
    assert math.isnan(index)
    assert reasons == ["perf_index_not_finite:nan"]
    assert run_gate.verdict(reasons) is False


# --------------------------------------------------------------------------- #
# (b) +Inf sample: same hard failure
# --------------------------------------------------------------------------- #


def test_inf_sample_is_a_hard_failure():
    raw = _raw([_rep()] * 3, [_rep(out=float("inf")), _rep(), _rep()])

    reasons = run_gate.sample_failure_reasons(raw)
    assert reasons == [
        "unusable_sample:decode_b8.candidate.out_tok_s_0=inf",
        "unusable_sample:decode_b1.candidate.out_tok_s_0=inf",
        "unusable_sample:prefill_512.candidate.out_tok_s_0=inf",
    ]

    metrics = _metrics_from_raw(raw)
    for case in CASES:
        assert math.isfinite(metrics[case]["candidate"]["primary_tok_s"])

    _, gate_reasons = run_gate.decide(metrics, _rounds(), _args(), set())
    assert run_gate.verdict(reasons + gate_reasons) is False


def test_inf_ratio_fails_instead_of_sailing_past_the_floor():
    metrics = _metrics((1.05, 1.05, 1.05))
    metrics["decode_b8"]["ratio_tok_s"] = float("inf")
    index, reasons = run_gate.decide(metrics, _rounds(), _args(), set())
    assert index == float("inf")
    assert reasons == ["perf_index_not_finite:inf"]
    assert run_gate.verdict(reasons) is False


def test_zero_and_negative_samples_are_hard_failures():
    raw = _raw([_rep()] * 2, [_rep(ttft=0.0), _rep(ttft=-1.0)])
    assert run_gate.sample_failure_reasons(raw) == [
        "unusable_sample:decode_b8.candidate.ttft_p50_ms_0=0.0",
        "unusable_sample:decode_b8.candidate.ttft_p50_ms_1=-1.0",
        "unusable_sample:decode_b1.candidate.ttft_p50_ms_0=0.0",
        "unusable_sample:decode_b1.candidate.ttft_p50_ms_1=-1.0",
        "unusable_sample:prefill_512.candidate.ttft_p50_ms_0=0.0",
        "unusable_sample:prefill_512.candidate.ttft_p50_ms_1=-1.0",
    ]


def test_legitimately_missing_value_is_not_called_corrupt():
    """prefill_512 genuinely has no decode throughput; ``None`` stays innocent."""
    raw = _raw(
        [_rep(decode=None)] * 2,
        [_rep(out=105.0, decode=None, ttft=190.0)] * 2,
    )
    # Only prefill_512 has no decode phase.  The decode cases must keep their
    # decode samples, or the metric-identity guard (cycle 221001) fires -- which
    # is the correct behaviour there, but not what this test is about.
    for side, value in (("baseline", 100.0), ("candidate", 105.0)):
        for case in ("decode_b1", "decode_b8"):
            for rep in raw[side][case]:
                rep["decode_tok_s"] = value
    assert run_gate.sample_failure_reasons(raw) == []
    metrics = _metrics_from_raw(raw)
    assert metrics["prefill_512"]["baseline"]["decode_tok_s"] is None
    _, reasons = run_gate.decide(metrics, _rounds(), _args(), set())
    assert run_gate.verdict(reasons) is True


def test_sample_reasons_carry_the_structural_g4_signal():
    """G4 now keys on the ``unusable_sample:`` prefix, not on the letters "cv"."""
    bad = run_gate.sample_failure_reasons(
        _raw([_rep()], [_rep(out=float("nan"), decode=float("inf"), ttft=0.0)])
    )
    assert bad
    for reason in bad:
        assert reason.startswith("unusable_sample:")


# --------------------------------------------------------------------------- #
# (c) All-finite runs must keep today's exact verdict
# --------------------------------------------------------------------------- #


def _recorded_112001():
    """Exact values from benchmarks/results/gates/112001/comparison.json.

    A real all-finite run: ratio 0.953 on decode_b1, perf_index 0.999606.
    """
    metrics = {
        "decode_b8": {
            "baseline": {"primary_tok_s_cv": 0.03099482110378441,
                         "samples": 8, "ttft_cv": 0.05123971583398678},
            "candidate": {"primary_tok_s_cv": 0.06151774959576389,
                          "samples": 8, "ttft_cv": 0.015701994854038066},
            "ratio_tok_s": 1.002089321104325,
        },
        "decode_b1": {
            "baseline": {"primary_tok_s_cv": 0.07803408773546343,
                         "samples": 8, "ttft_cv": 0.04112898842658534},
            "candidate": {"primary_tok_s_cv": 0.03858189526866813,
                          "samples": 8, "ttft_cv": 0.012829072609487981},
            "ratio_tok_s": 0.9534560582172712,
        },
        "prefill_512": {
            "baseline": {"primary_tok_s_cv": 0.01903873004380218,
                         "samples": 8, "ttft_cv": 0.019099910290802123},
            "candidate": {"primary_tok_s_cv": 0.014070858639828505,
                          "samples": 8, "ttft_cv": 0.013895809349367376},
            "ratio_ttft_base_over_candidate": 1.0453914602136043,
        },
    }
    rounds = [
        {"perf_index": value}
        for value in (0.9418688169848464, 1.055470363343048,
                      0.9975187662717083, 1.0519616044281728)
    ]
    return metrics, rounds, _args(), set()


def _passing():
    return _metrics((1.05, 1.05, 1.05)), _rounds(), _args(), set()


def _cv_breach():
    return _metrics((1.05, 1.05, 1.05), cvs=(0.01, 0.09)), _rounds(), _args(), set()


def _sentinel_wide_band():
    # Sentinel case: 0.92 ratio and 0.15 spread are inside its wider band.
    return _metrics((0.92, 1.05, 1.05), cvs=(0.01, 0.15)), _rounds(), _args(), {"decode_b8"}


def _missing_ratio():
    return _metrics((1.05, 1.05, None)), _rounds(), _args(), set()


def _inconsistent_rounds():
    return (
        _metrics((1.05, 1.05, 1.05)),
        [{"perf_index": value} for value in (0.99, 1.0, 1.01, 1.0)],
        _args(),
        set(),
    )


def _no_consistency():
    metrics, rounds, _args_, sentinel = _inconsistent_rounds()
    return metrics, rounds, _args(no_consistency=True), sentinel


def _below_floor():
    return _metrics((1.05, 1.02, 1.05)), _rounds(), _args(), set()


SCENARIOS = {
    "recorded_112001": _recorded_112001,
    "passing": _passing,
    "cv_breach": _cv_breach,
    "sentinel_wide_band": _sentinel_wide_band,
    "missing_ratio": _missing_ratio,
    "inconsistent_rounds": _inconsistent_rounds,
    "no_consistency": _no_consistency,
    "below_floor": _below_floor,
}


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_finite_runs_keep_todays_exact_verdict(name):
    metrics, rounds, args, sentinel = SCENARIOS[name]()

    legacy_index, legacy_reasons = _legacy_decide(metrics, rounds, args, sentinel)
    index, reasons = run_gate.decide(metrics, rounds, args, sentinel)

    assert reasons == legacy_reasons, "all-finite failure_reasons changed"
    assert index == legacy_index, "all-finite perf_index changed"
    assert run_gate.verdict(reasons) == (not legacy_reasons)


def test_recorded_run_keeps_its_historical_strings():
    metrics, rounds, args, sentinel = _recorded_112001()
    index, reasons = run_gate.decide(metrics, rounds, args, sentinel)
    assert reasons == ["decode_b1_regressed:0.953", "perf_index=1.000<1.03"]
    assert run_gate.verdict(reasons) is False
    assert round(index, 6) == 0.999606


def test_finite_raw_end_to_end_is_unchanged():
    raw = _raw([_rep()] * 4, [_rep(out=105.0, decode=105.0, ttft=190.0)] * 4)
    assert run_gate.sample_failure_reasons(raw) == []

    metrics = _metrics_from_raw(raw)
    for case in CASES:
        # The collect() output schema is unchanged.
        assert set(metrics[case]["baseline"]) == {
            "out_tok_s", "decode_tok_s", "primary_tok_s", "primary_tok_s_values",
            "primary_tok_s_cv", "ttft_p50_ms", "ttft_values", "ttft_cv", "samples",
        }
        assert metrics[case]["baseline"]["samples"] == 4

    legacy = _legacy_decide(metrics, _rounds(), _args(), set())
    new = run_gate.decide(metrics, _rounds(), _args(), set())
    assert new == legacy
    assert run_gate.verdict(new[1]) is True


def test_guard_only_ever_adds_reasons_never_removes_them():
    """A corrupt sample can turn a pass into a failure, never the reverse."""
    finite = _raw([_rep()] * 3, [_rep()] * 3)
    corrupt = _raw([_rep()] * 3, [_rep(), _rep(decode=float("nan")), _rep()])

    finite_reasons = run_gate.sample_failure_reasons(finite)
    assert finite_reasons == []
    assert run_gate.verdict(finite_reasons) is True

    corrupt_reasons = run_gate.sample_failure_reasons(corrupt)
    assert corrupt_reasons
    assert run_gate.verdict(corrupt_reasons) is False
