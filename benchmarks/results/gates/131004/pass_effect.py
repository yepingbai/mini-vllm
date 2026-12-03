#!/usr/bin/env python3
"""How much of a gate cell's CV is the start-order pass step?

run_gate splits a 4-round draw into two passes that start the two servers in
opposite order, because A/A calibration showed the *second* server started is
~2% faster even on identical code (see ``pass_windows`` in scripts/run_gate.py).
The design assumes the pooled medians cancel that bias.

This script asks the complementary question: does that ~2% advantage last for
the whole pass, and if so how much of each cell's coefficient of variation is
just the pass step?  ``raw.json`` stores 8 samples per side per case, two per
round in round order, so samples 0-3 belong to the baseline-first pass and
samples 4-7 to the candidate-first pass.

For every cell (draw x case x side x metric) it computes

    total variance      = var of the 8 samples
    between-pass var    = 4*(m_pass1-m)^2 + 4*(m_pass2-m)^2  over 8 samples
    pass share          = between-pass / total
    within-pass CV      = sqrt(mean within-pass variance) / mean

and then replays the gate's own CV limit (0.08, ``--max-cv``) both ways: as
shipped (all 8 samples) and within-pass only.

Read-only: opens archived comparison.json / raw.json, runs no benchmark.
"""

from __future__ import annotations

import glob
import json
import math
import os
import statistics as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
GATES = os.path.join(ROOT, "benchmarks", "results", "gates")

CV_LIMIT = 0.08
CASES = ("decode_b8", "decode_b1", "prefill_512")
#: the 15 same-code draws (dir names; labels are 112156/null_recalibration.py SOURCES)
AA_IDS = {
    "gate_aa", "gate_aa105009", "gate_aa3", "gate_aa4",
    "110003", "111224", "113627", "122003", "200739", "231304",
    "114004", "122008", "123009", "125002", "130001",
}
#: the CV guard reads primary_tok_s and ttft, exactly like run_gate.decide().
METRICS = ("primary_tok_s", "ttft_p50_ms")


def cells():
    """Yield (draw, case, side, metric, [8 values]) from the arrays CV is computed on.

    ``comparison.json`` stores ``primary_tok_s_values`` and ``ttft_values`` -- exactly the
    eight per-side samples that ``run_gate.decide()`` feeds to its CV estimator, two per
    round in round order.  (raw.json's per-request rows carry out_tok_s/decode_tok_s but
    no primary_tok_s, so it is not the same series.)
    """
    for path in sorted(glob.glob(os.path.join(GATES, "*", "comparison.json"))):
        draw = os.path.basename(os.path.dirname(path))
        try:
            with open(path) as fh:
                comp = json.load(fh)
        except (OSError, ValueError):
            continue
        metrics = comp.get("metrics") or {}
        for case in CASES:
            for side in ("baseline", "candidate"):
                blk = ((metrics.get(case) or {}).get(side)) or {}
                for metric, field in (("primary_tok_s", "primary_tok_s_values"),
                                      ("ttft_p50_ms", "ttft_values")):
                    vals = blk.get(field)
                    if not isinstance(vals, list) or len(vals) != 8:
                        continue
                    if any(v is None or not isinstance(v, (int, float)) or not math.isfinite(v)
                           for v in vals):
                        continue
                    yield draw, case, side, metric, [float(v) for v in vals]


def decompose(vals):
    """Split the 8 samples into the two passes; return variance terms."""
    m = st.fmean(vals)
    total_var = st.fmean([(v - m) ** 2 for v in vals])
    if total_var <= 0:
        return None
    p1, p2 = vals[:4], vals[4:]
    m1, m2 = st.fmean(p1), st.fmean(p2)
    between = (4 * (m1 - m) ** 2 + 4 * (m2 - m) ** 2) / 8.0
    within = (sum((v - m1) ** 2 for v in p1) + sum((v - m2) ** 2 for v in p2)) / 6.0
    cv_all = math.sqrt(total_var) / m
    cv_within = math.sqrt(within) / m if within >= 0 else 0.0
    return {
        "cv_all": cv_all,
        "cv_within": cv_within,
        "pass_share": between / total_var,
        "step_pct": 100.0 * (m2 - m1) / m,
    }


def main():
    rows = []
    for draw, case, side, metric, vals in cells():
        d = decompose(vals)
        if d is None:
            continue
        d.update(draw=draw, case=case, side=side, metric=metric)
        rows.append(d)

    breaches_all = [r for r in rows if r["cv_all"] > CV_LIMIT]
    breaches_within = [r for r in rows if r["cv_within"] > CV_LIMIT]
    shares = [r["pass_share"] for r in rows]
    steps = [r["step_pct"] for r in rows]

    # per-draw: does the draw have any cell over the limit, both ways?
    def draws_with_breach(key):
        return sorted({r["draw"] for r in rows if r[key] > CV_LIMIT})

    # Per (metric, side) the pass step is signed: the *second* server started is the
    # fast one, so in pass 1 the candidate is second and in pass 2 the baseline is, which
    # pushes tok_s up for the baseline in pass 2 and down for the candidate.
    def signed_table(sel):
        out = {}
        for metric in METRICS:
            for side in ("baseline", "candidate"):
                rs = [r for r in rows if sel(r) and r["metric"] == metric and r["side"] == side]
                if not rs:
                    continue
                out[f"{metric}/{side}"] = {
                    "n": len(rs),
                    "step_pct_mean": round(st.fmean([r["step_pct"] for r in rs]), 3),
                    "step_pct_median": round(st.median([r["step_pct"] for r in rs]), 3),
                    "pass_share_mean": round(st.fmean([r["pass_share"] for r in rs]), 4),
                }
        return out

    report = {
        "by_metric_side_aa": signed_table(lambda r: r["draw"] in AA_IDS),
        "by_metric_side_all": signed_table(lambda r: True),
        "schema": 1,
        "limit": CV_LIMIT,
        "note": (
            "raw.json holds 8 samples per side per case, two per round in round order, so "
            "samples 0-3 are the baseline-first pass and 4-7 the candidate-first pass. "
            "cv_within is the CV you would get if the pass step were removed (pooled "
            "within-pass SD over the two 4-sample blocks); it is a counterfactual, not a "
            "proposed rule change."
        ),
        "cells": len(rows),
        "draws": len({r["draw"] for r in rows}),
        "pass_share_of_variance": {
            "mean": round(st.fmean(shares), 4),
            "median": round(st.median(shares), 4),
            "share_over_0.5": round(sum(1 for s in shares if s > 0.5) / len(shares), 4),
        },
        "pass_step_pct": {
            "mean": round(st.fmean(steps), 3),
            "median": round(st.median(steps), 3),
            "stdev": round(st.stdev(steps), 3),
            "frac_negative": round(sum(1 for s in steps if s < 0) / len(steps), 3),
        },
        "breaches": {
            "cells_all": len(breaches_all),
            "cells_within_pass": len(breaches_within),
            "draws_all": draws_with_breach("cv_all"),
            "draws_within_pass": draws_with_breach("cv_within"),
            "kept_cells": [
                {"draw": r["draw"], "case": r["case"], "side": r["side"], "metric": r["metric"],
                 "cv_all": round(r["cv_all"], 4), "cv_within": round(r["cv_within"], 4)}
                for r in sorted(breaches_all, key=lambda r: -r["cv_all"])
            ],
        },
        "cv_all_median": round(st.median([r["cv_all"] for r in rows]), 4),
        "cv_within_median": round(st.median([r["cv_within"] for r in rows]), 4),
    }
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
