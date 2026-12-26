#!/usr/bin/env python3
"""Variance budget of a gate draw: where the 1.5% draw-to-draw spread comes from.

Cycle 131004 showed the four rounds are two blocks: rounds 3-4 (candidate-first pass)
sit ~1.65% below rounds 1-2 on the same code, a level shift that does not decay inside
a pass.  That leaves the obvious next accounting question:

    the null pool's draw-to-draw SD is 1.49% (P_r4, n = 13).  Is that spread
    (a) the pass step itself varying from draw to draw,
    (b) per-round noise, or
    (c) something at the session level that no round structure explains?

The answer decides which knob the vote should touch: more rounds buys blocks, more
reps buys samples inside a block, more draws buys draw-level averaging -- and they are
NOT interchangeable.

For every four-round draw this script computes, from the four round ratios:

    m      = mean of the four
    step   = mean(r3,r4) - mean(r1,r2)          (the pass step)
    sigma_w= pooled within-pass SD (df 2: one pair per pass)
    med    = median of the four                 (the statistic the gate uses)

and then decomposes Var(med) over draws into the part a single draw's within-pass noise
predicts and the excess (the session/level term).  Read-only: opens comparison.json.
"""

from __future__ import annotations

import glob
import json
import math
import os
import statistics as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
GATES = os.path.join(ROOT, "benchmarks", "results", "gates")

AA_IDS = {
    "gate_aa", "gate_aa105009", "gate_aa3", "gate_aa4",
    "110003", "111224", "113627", "122003", "200739", "231304",
    "114004", "122008", "123009", "125002", "130001",
}


def draws():
    out = []
    for path in sorted(glob.glob(os.path.join(GATES, "*", "comparison.json"))):
        draw = os.path.basename(os.path.dirname(path))
        try:
            with open(path) as fh:
                comp = json.load(fh)
        except (OSError, ValueError):
            continue
        rounds = comp.get("rounds") or []
        if len(rounds) != 4:
            continue
        try:
            vals = [float(r["perf_index"]) for r in rounds]
        except (KeyError, TypeError, ValueError):
            continue
        if any(not math.isfinite(v) for v in vals):
            continue
        out.append((draw, vals))
    return out


def stats(vals):
    m = st.fmean(vals)
    p1, p2 = vals[:2], vals[2:]
    m1, m2 = st.fmean(p1), st.fmean(p2)
    sigma_w = math.sqrt((st.variance(p1) + st.variance(p2)) / 2.0)
    return {
        "mean": m,
        "step": m2 - m1,
        "sigma_w": sigma_w,
        "median": st.median(vals),
        "spread": max(vals) - min(vals),
    }


def summarise(pairs, label):
    rows = [(d, stats(v)) for d, v in pairs]
    steps = [r["step"] for _, r in rows]
    sigmas = [r["sigma_w"] for _, r in rows]
    medians = [r["median"] for _, r in rows]
    means = [r["mean"] for _, r in rows]
    # the median of [a1,a2,b1,b2] with a pass step takes one value from each pass, so
    # its noise is roughly an order statistic of the two pairs, not sigma_w/sqrt(4).
    pred_median_sd = math.sqrt(2.0) * st.fmean(sigmas) / 2.0 * 1.41
    var_median = st.variance(medians) if len(medians) > 1 else 0.0
    sd_step = st.stdev(steps) if len(steps) > 1 else 0.0
    return {
        "label": label,
        "n": len(rows),
        "mean_of_means_pct": round(100.0 * st.fmean(means) - 100.0, 4),
        "sd_of_medians_pct": round(100.0 * math.sqrt(var_median), 4),
        "sd_of_means_pct": round(100.0 * math.sqrt(st.variance(means)), 4) if len(means) > 1 else 0.0,
        "pass_step_pct": {
            "mean": round(100.0 * st.fmean(steps), 3),
            "sd": round(100.0 * sd_step, 3),
            "min": round(100.0 * min(steps), 3),
            "max": round(100.0 * max(steps), 3),
        },
        "sigma_round_within_pass_pct": {
            "mean": round(100.0 * st.fmean(sigmas), 3),
            "median": round(100.0 * st.median(sigmas), 3),
        },
        "predicted_median_sd_from_within_pass_pct": round(100.0 * pred_median_sd, 4),
        "unexplained_median_sd_pct": round(
            100.0 * math.sqrt(max(0.0, var_median - pred_median_sd ** 2)), 4
        ),
        "round_spread_pct_mean": round(100.0 * st.fmean([r["spread"] for _, r in rows]), 3),
        "pass_step_share_of_round_variance": round(
            (st.fmean([r["step"] ** 2 for _, r in rows]) / 4.0)
            / st.fmean([r["step"] ** 2 / 4.0 + r["sigma_w"] ** 2 for _, r in rows]),
            4,
        ),
    }


def main():
    all_pairs = draws()
    aa = [(d, v) for d, v in all_pairs if d in AA_IDS]
    report = {
        "schema": 1,
        "note": (
            "Round values are perf_index per ABBA round. sigma_w is the pooled within-pass SD "
            "(two pairs, df 2). The predicted median SD treats the 4-round median as the mean of "
            "one order statistic from each pass (factor sqrt(2)*1.41/2 ~ 1.0 * sigma_w) -- an "
            "approximation, so read it as a scale, not an exact prediction. Anything left after "
            "subtracting it from the observed median SD is draw-to-draw (session) level."
        ),
        "aa": summarise(aa, "same-code A/A draws"),
        "all": summarise(all_pairs, "all four-round draws"),
    }
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
