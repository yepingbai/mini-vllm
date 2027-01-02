"""Does a robust per-cell centre (median of the 8 samples) kill the same-code 1.0316?

141004 showed the per-field CV split is not free: it releases 111224, a same-code A/A draw whose
perf_index is 1.0316.  The alternative is not to loosen a guard but to make the cell centre
robust: run_gate averages the 8 in-cell samples (``primary_tok_s`` / ``ttft_p50_ms``), and 111224
is exactly a draw where the b1 window wandered (ttft CV 0.090).  A median of the same 8 samples
keeps every sample, every round, the bar and the CV rule identical -- it only changes the centre.

This script recomputes, for every archived draw that has a comparison.json,

    pi_mean (must reproduce the recorded perf_index -> the replay is faithful)
    pi_median (same formula, median of the 8 samples instead of the mean)

and reports the A/A spread of both, plus every verdict that would change at bar 1.03.

Read-only: opens archived comparison.json, runs no benchmark, changes nothing.
"""

from __future__ import annotations

import json
import os
import statistics as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
GATES = os.path.join(ROOT, "benchmarks", "results", "gates")
BAR = 1.03
AA_IDS = ["110003", "111224", "113627", "122003", "200739", "231304", "114004",
          "122008", "123009", "125002", "130001"]


def agg(vals, how):
    vals = [v for v in vals if v is not None]
    if not vals:
        return None
    return st.median(vals) if how == "median" else st.mean(vals)


def pi_of(comp, how):
    m = comp["metrics"]
    parts = []
    for case in ("decode_b1", "decode_b8"):
        b = agg(m[case]["baseline"]["primary_tok_s_values"], how)
        c = agg(m[case]["candidate"]["primary_tok_s_values"], how)
        parts.append(c / b)
    b = agg(m["prefill_512"]["baseline"]["ttft_values"], how)
    c = agg(m["prefill_512"]["candidate"]["ttft_values"], how)
    parts.append(b / c)
    return (parts[0] * parts[1] * parts[2]) ** (1.0 / 3.0), parts


def main():
    rows = []
    for rid in AA_IDS:
        path = os.path.join(GATES, rid, "comparison.json")
        if not os.path.exists(path):
            continue
        comp = json.load(open(path))
        pi_mean, parts_mean = pi_of(comp, "mean")
        pi_med, parts_med = pi_of(comp, "median")
        rows.append({
            "draw": rid,
            "recorded_pi": comp.get("perf_index"),
            "pi_mean": round(pi_mean, 6),
            "pi_median": round(pi_med, 6),
            "median_reproduces_recorded": abs(pi_med - comp["perf_index"]) < 5e-4,
            "mean_reproduces_recorded": abs(pi_mean - comp["perf_index"]) < 5e-4,
            "delta_median_minus_mean": round(pi_med - pi_mean, 6),
            "case_ratios_mean": [round(p, 4) for p in parts_mean],
            "case_ratios_median": [round(p, 4) for p in parts_med],
            "mean_above_bar": pi_mean >= BAR,
            "median_above_bar": pi_med >= BAR,
        })

    def sd(key):
        vals = [r[key] for r in rows]
        return st.pstdev(vals) if len(vals) > 1 else 0.0

    flips = [r for r in rows if r["mean_above_bar"] != r["median_above_bar"]]
    out = {
        "n_draws": len(rows),
        "bar": BAR,
        "median_reproduces_recorded_all": all(r["median_reproduces_recorded"] for r in rows),
        "mean_reproduces_recorded_all": all(r["mean_reproduces_recorded"] for r in rows),
        "n_mean_reproduces": sum(r["mean_reproduces_recorded"] for r in rows),
        "sd_pi_mean_pct": round(sd("pi_mean") * 100, 4),
        "sd_pi_median_pct": round(sd("pi_median") * 100, 4),
        "mean_of_pi_mean": round(st.mean([r["pi_mean"] for r in rows]), 6),
        "mean_of_pi_median": round(st.mean([r["pi_median"] for r in rows]), 6),
        "verdict_flips": [{"draw": r["draw"], "pi_mean": r["pi_mean"], "pi_median": r["pi_median"]}
                          for r in flips],
        "rows": rows,
        "verdict": "",
    }
    out["verdict"] = (
        "median centre: A/A spread %.3f%% vs %.3f%% (mean), %d verdict flips at bar %.2f"
        % (out["sd_pi_median_pct"], out["sd_pi_mean_pct"], len(flips), BAR))
    json.dump(out, open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                     "estimator_swap.json"), "w"), indent=1, sort_keys=True)
    print("median reproduces recorded:", out["median_reproduces_recorded_all"],
          "| mean reproduces:", out["n_mean_reproduces"], "/", len(rows))
    print("sd mean %.3f%%  median %.3f%%" % (out["sd_pi_mean_pct"], out["sd_pi_median_pct"]))
    print("centre mean %.4f median %.4f" % (out["mean_of_pi_mean"], out["mean_of_pi_median"]))
    for r in rows:
        print(f"  {r['draw']:>8} mean={r['pi_mean']:.4f} median={r['pi_median']:.4f} "
              f"d={r['delta_median_minus_mean']:+.4f}")
    print("flips:", out["verdict_flips"])


main()
