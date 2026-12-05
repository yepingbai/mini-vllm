#!/usr/bin/env python3
"""Where inside a gate does the ratio move? Order/drift forensics over the archive.

The gate runs four rounds per draw.  run_gate fixes the structure: rounds 1-2 are the
baseline-first pass, rounds 3-4 the candidate-first pass, and the arms alternate
ABBA / BAAB inside a pass:

    round 1: ABBA  (baseline-first pass)
    round 2: BAAB  (baseline-first pass)
    round 3: ABBA  (candidate-first pass)
    round 4: BAAB  (candidate-first pass)

so round position is *perfectly confounded* with the pass: 1-2 vs 3-4 is "earlier vs
later" and "baseline opened vs candidate opened" at the same time.  What is separable
is the within-pass pair (1 vs 2, 3 vs 4) -- same start_order, different arm order --
and the pass-to-pass shift.

On the same-code (A/A) draws the true ratio is 1.0 in every position, so any structure
left in the four round ratios is measurement, not code.  This script measures:

  * the mean deviation of each round position from its own draw centre,
  * the within-pass drift (r2 - r1, r4 - r3),
  * the pass shift (mean(r3, r4) - mean(r1, r2)),
  * how often the last round is the draw's minimum,
  * the same three views per gate case,

for the A/A pool and for all four-round draws (per-draw centring removes each draw's
own level, so a candidate's true effect drops out of the position means).

Read-only: it opens comparison.json files and prints JSON.  No benchmark is run.
"""

from __future__ import annotations

import glob
import json
import math
import os
import statistics as st

# <repo>/benchmarks/results/gates/131004/round_order.py -> parents[4] is the repo root
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
GATES = os.path.join(ROOT, "benchmarks", "results", "gates")

#: the same-code draws (see 112156/null_recalibration.py SOURCES); A/A means the
#: candidate and the baseline are the same sha, so the expected ratio is 1.0.
AA_IDS = {
    # dir names in benchmarks/results/gates/ for the 15 same-code draws; the
    # (run_id, label) pairs are 112156/null_recalibration.py's SOURCES.
    "gate_aa", "gate_aa105009", "gate_aa3", "gate_aa4",
    "110003", "111224", "113627", "122003", "200739", "231304",
    "114004", "122008", "123009", "125002", "130001",
}
CASES = ("decode_b8", "decode_b1", "prefill_512")


def draws():
    """Return [(run_id, [round, round, round, round])] for every four-round draw."""
    out = []
    for path in sorted(glob.glob(os.path.join(GATES, "*", "comparison.json"))):
        run_id = os.path.basename(os.path.dirname(path))
        try:
            with open(path) as fh:
                comp = json.load(fh)
        except (OSError, ValueError):
            continue
        rounds = comp.get("rounds") or []
        if len(rounds) != 4:
            continue
        if any(r.get("perf_index") is None for r in rounds):
            continue
        out.append((run_id, rounds))
    return out


def series(rounds, key):
    vals = []
    for r in rounds:
        v = r.get(key)
        if v is None or (isinstance(v, float) and not math.isfinite(v)):
            return None
        vals.append(float(v))
    return vals


def positions(vals):
    """Deviation of each of the four values from the draw's own mean."""
    m = st.fmean(vals)
    return [v - m for v in vals]


def summarise(pairs, key):
    """pairs: [(run_id, rounds)].  Aggregate the position/drift statistics."""
    devs = []          # 4 deviations per draw
    d12, d34 = [], []  # within-pass drift
    shift = []         # pass 2 - pass 1
    last_is_min = 0
    per_case_devs = {c: [] for c in CASES}
    used = []
    for run_id, rounds in pairs:
        vals = series(rounds, key)
        if vals is None:
            continue
        used.append(run_id)
        dev = positions(vals)
        devs.append(dev)
        d12.append(vals[1] - vals[0])
        d34.append(vals[3] - vals[2])
        shift.append(st.fmean(vals[2:]) - st.fmean(vals[:2]))
        if min(range(4), key=lambda i: vals[i]) == 3:
            last_is_min += 1
        if key == "perf_index":
            for c in CASES:
                cv = series(rounds, c)
                if cv is not None:
                    per_case_devs[c].append(positions(cv))

    n = len(devs)
    if n == 0:
        return {"n": 0}
    out = {
        "n": n,
        "ids": used,
        # mean deviation of each position from the draw centre, in % of the ratio
        "position_mean_pct": [round(100.0 * st.fmean(d[i] for d in devs), 3) for i in range(4)],
        # r2-r1 and r4-r3: same start_order, so this is pure within-pass drift
        "within_pass_p1_pct": round(100.0 * st.fmean(d12), 3),
        "within_pass_p2_pct": round(100.0 * st.fmean(d34), 3),
        "within_pass_pooled_pct": round(100.0 * st.fmean(d12 + d34), 3),
        "within_pass_pooled_t": round(_t(d12 + d34), 2),
        # pass 2 minus pass 1: later rounds, but also the candidate-opened pass
        "pass_shift_pct": round(100.0 * st.fmean(shift), 3),
        "pass_shift_t": round(_t(shift), 2),
        "last_round_is_min_of_4": last_is_min,
        "last_round_is_min_rate": round(last_is_min / n, 3),
        "expected_rate_if_no_structure": 0.25,
    }
    if key == "perf_index":
        out["per_case_position_mean_pct"] = {
            c: [round(100.0 * st.fmean(d[i] for d in per_case_devs[c]), 3) for i in range(4)]
            for c in CASES if per_case_devs[c]
        }
    return out


def _t(xs):
    """One-sample t of xs against zero (no scipy here)."""
    n = len(xs)
    if n < 2:
        return 0.0
    sd = st.stdev(xs)
    if sd == 0:
        return 0.0
    return st.fmean(xs) / (sd / math.sqrt(n))


def main():
    all_pairs = draws()
    aa_pairs = [(r, rs) for r, rs in all_pairs if r in AA_IDS]
    report = {
        "schema": 1,
        "note": (
            "Round position is confounded with the pass by construction (rounds 1-2 are the "
            "baseline-first pass, 3-4 the candidate-first pass), so position_means mix 'later' "
            "with 'candidate opened'. within_pass_* compares rounds that share a start_order and "
            "differ only in arm order; pass_shift is the confounded contrast. Per-draw centring "
            "removes each draw's own level, so a candidate's true effect cancels."
        ),
        "aa": summarise(aa_pairs, "perf_index"),
        "all": summarise(all_pairs, "perf_index"),
    }
    report["aa_by_case"] = report["aa"].get("per_case_position_mean_pct")
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
