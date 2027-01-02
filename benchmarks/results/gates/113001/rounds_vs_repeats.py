"""How much resolution do extra rounds buy versus extra independent draws?

The gate's estimator is `median` of `rounds` per-round perf_index values inside ONE
draw.  `ANALYSIS_GATE_POWER.md` assumed those rounds were independent, which made it
expect SE ~ 1/sqrt(rounds).  `ANALYSIS_NULL_RECALIBRATION.md` showed the realised SE is
1.5-2.1%, far above 1.08%.

This script answers the immediate follow-up -- "then just run more rounds" -- using only
archived same-code A/A draws.  Model: two-level random effects
    y_ij = mu + b_i + e_ij ,  b_i ~ (0, sigma_b^2) draw-level, e_ij ~ (0, sigma_w^2) round-level
estimated nonparametrically: draw a draw with replacement (carries b_i), then draw `k`
rounds with replacement from that draw's archived rounds (carries e_ij).  The statistic is
mean over m independent draws of median(rounds).  Fixed seed, so the numbers are stable.

Nothing is simulated about the *effect*: mu is the archived data itself, i.e. a true effect
of zero.  Only "what would k rounds / m draws have looked like" is resampled.
"""
import json
import math
import os
import random
import statistics as st

_HERE = os.path.abspath(__file__)
ROOT = _HERE
for _ in range(5):
    ROOT = os.path.dirname(ROOT)
GATES = os.path.join(ROOT, "benchmarks", "results", "gates")

# 4-round same-code A/A draws (the only ones whose round vector is gate-comparable).
SOURCES = [
    "aa_calibration/gate_aa105009",
    "aa_calibration/gate_aa4",
    "110003",
    "111224",
    "113627",
    "122003",
    "200739",
    "231304",
    "114004",
]
BAR = 1.03
CONSISTENCY = 1.0  # median of rounds must exceed this
REPS = 40000
SEED = 20261203


def load():
    out = []
    for rel in SOURCES:
        c = json.load(open(os.path.join(GATES, rel, "comparison.json")))
        out.append(
            {
                "label": rel,
                "perf_index": c["perf_index"],
                "rounds": [r["perf_index"] for r in c["rounds"]],
            }
        )
    return out


def anova(draws):
    """One-way random effects: sigma_w^2 from within, sigma_b^2 from between."""
    k = min(len(d["rounds"]) for d in draws)
    within = [st.stdev(d["rounds"]) for d in draws]
    sw2 = sum(w * w for w in within) / len(within)
    means = [st.mean(d["rounds"]) for d in draws]
    grand = st.mean(means)
    msb = sum((m - grand) ** 2 for m in means) / (len(means) - 1)
    sb2 = max(msb - sw2 / k, 0.0)
    return {"k": k, "sigma_w": math.sqrt(sw2), "sigma_b": math.sqrt(sb2),
            "sd_draw_means": st.stdev(means)}


def bootstrap(draws, m_draws, k_rounds, rng):
    """SD of mean-over-m of median-over-k under (draw, round) resampling."""
    vals = []
    for _ in range(REPS):
        acc = 0.0
        for _ in range(m_draws):
            d = rng.choice(draws)
            sample = [rng.choice(d["rounds"]) for _ in range(k_rounds)]
            acc += st.median(sample)
        vals.append(acc / m_draws)
    mean = st.mean(vals)
    sd = st.stdev(vals)
    above = sum(1 for v in vals if v >= BAR) / len(vals)
    consistent = sum(1 for v in vals if v > CONSISTENCY) / len(vals)
    return {
        "m_draws": m_draws,
        "k_rounds": k_rounds,
        "n_samples_equiv": m_draws * k_rounds,
        "mean": mean,
        "sd": sd,
        "p_at_or_above_bar_at_zero_effect": above,
        "p_consistency_at_zero_effect": consistent,
        "p_accept_at_zero_effect": above,
    }


def mde_from_sd(sd, target_clear=0.90):
    """Effect d such that P(mean >= 1.03) = target_clear under N(1+d, sd)."""
    # invert the normal CDF with a rational approximation (Acklam) to avoid scipy
    def norm_ppf(p):
        a = [-3.969683028665376e01, 2.209460984245205e02, -2.759285104469687e02,
             1.383577518672690e02, -3.066479806614716e01, 2.506628277459239e00]
        b = [-5.447609879822406e01, 1.615858368580409e02, -1.556989798598866e02,
             6.680131188771972e01, -1.328068155288572e01]
        c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e00,
             -2.549732539343734e00, 4.374664141464968e00, 2.938163982698783e00]
        d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e00,
             3.754408661907416e00]
        plow, phigh = 0.02425, 1 - 0.02425
        if p < plow:
            q = math.sqrt(-2 * math.log(p))
            return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
                   ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
        if p > phigh:
            q = math.sqrt(-2 * math.log(1 - p))
            return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
                    ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
        q = p - 0.5
        r = q * q
        return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / \
               (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1)

    z = norm_ppf(target_clear)
    return (BAR - 1.0) + z * sd


def main():
    draws = load()
    comp = anova(draws)
    rng = random.Random(SEED)

    grid = [(1, 4), (1, 8), (1, 16), (2, 4), (3, 4)]
    cells = []
    for m, k in grid:
        b = bootstrap(draws, m, k, rng)
        b["mde_90"] = mde_from_sd(b["sd"])
        cells.append(b)

    base = next(c for c in cells if c["m_draws"] == 1 and c["k_rounds"] == 4)
    for c in cells:
        c["sd_vs_shipped"] = c["sd"] / base["sd"]

    # Analytic envelope: with the estimated components, SD at k rounds / m draws is
    # sqrt(sigma_b^2/m + sigma_w^2/(m*k)) -- the asymptote as k -> infinity is sigma_b/sqrt(m).
    env = []
    for m in (1, 2, 3):
        for k in (4, 8, 16, 64):
            env.append({
                "m_draws": m, "k_rounds": k,
                "model_sd": math.sqrt(comp["sigma_b"] ** 2 / m + comp["sigma_w"] ** 2 / (m * k)),
            })

    out = {
        "schema": "rounds-vs-repeats/1",
        "note": (
            "Same-code A/A round vectors only; true effect is exactly zero. Two-level "
            "nonparametric resampling of archived rounds estimates how the gate's median "
            "estimator behaves for different (independent draws m, rounds per draw k). "
            "The absolute level is empirical; extrapolation beyond the archived k=4 is model-based."
        ),
        "draws": draws,
        "variance_components": comp,
        "cells": cells,
        "shipped": {"m_draws": 1, "k_rounds": 4},
        "analytic_envelope": env,
        "headline": {
            "sd_k4": base["sd"],
            "sd_k8": next(c for c in cells if c["k_rounds"] == 8)["sd"],
            "sd_m2k4": next(c for c in cells if c["m_draws"] == 2)["sd"],
            "sd_m3k4": next(c for c in cells if c["m_draws"] == 3)["sd"],
            "rounds_gain_k4_to_k8": 1 - next(c for c in cells if c["k_rounds"] == 8)["sd"] / base["sd"],
            "repeats_gain_m1_to_m2": 1 - next(c for c in cells if c["m_draws"] == 2)["sd"] / base["sd"],
            "repeats_gain_m1_to_m3": 1 - next(c for c in cells if c["m_draws"] == 3)["sd"] / base["sd"],
            "irreducible_sd_as_k_grows": comp["sigma_b"],
        },
    }
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
