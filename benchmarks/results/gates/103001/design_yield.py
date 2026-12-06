"""Yield of the gate per unit of wall clock, for the designs actually on the table.

1. Deconvolve the observed perf_index distribution: var_true = var_obs - var_noise
   (noise SE taken from 101001), then shrink each draw toward the mean.
2. For each candidate design (bar, effective SE) compute the expected acceptance
   probability of every archived draw and average it: expected accept rate.
3. Multiply by the wall-clock cost of that design to get accepted-per-hour.

Read-only. Normal approximation throughout.
"""
import glob
import json
import math
import os
import statistics

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "design_yield.json")
SE_CURRENT = 0.01081  # 101001: SE of the 4-round perf_index
GATE_SECONDS = 226.3  # 100002: median gate_duration_s


def norm_sf(x):
    """P(Z > x)."""
    return 0.5 * math.erfc(x / math.sqrt(2))


def load():
    rows = []
    for p in sorted(glob.glob("benchmarks/ledger/*.json")):
        try:
            d = json.load(open(p))
        except Exception:
            continue
        if isinstance(d, dict) and d.get("kind") == "gate_comparison" and d.get("perf_index"):
            rows.append(d)
    return rows


def main():
    rows = load()
    pis = [d["perf_index"] for d in rows]
    mean = statistics.mean(pis)
    var_obs = statistics.variance(pis)
    var_noise = SE_CURRENT ** 2
    var_true = max(var_obs - var_noise, 1e-9)
    shrink = var_true / var_obs
    true_est = [mean + (p - mean) * shrink for p in pis]

    designs = {
        "current_4r_bar1.030": dict(bar=1.03, se=SE_CURRENT, samples=1.0),
        "reps2_bar1.030": dict(bar=1.03, se=SE_CURRENT / math.sqrt(2), samples=2.0),
        "reps4_bar1.030": dict(bar=1.03, se=SE_CURRENT / 2.0, samples=4.0),
        "E_8r_bar1.020": dict(bar=1.02, se=SE_CURRENT / math.sqrt(2), samples=2.0),
        "H_16r_bar1.020": dict(bar=1.02, se=SE_CURRENT / 2.0, samples=4.0),
        "reps4_bar1.014": dict(bar=1.014, se=SE_CURRENT / 2.0, samples=4.0),
    }
    table = {}
    for name, cfg in designs.items():
        per_draw = [norm_sf((cfg["bar"] - t) / cfg["se"]) for t in true_est]
        rate = statistics.mean(per_draw)
        cost = GATE_SECONDS * cfg["samples"]
        table[name] = {
            "bar": cfg["bar"],
            "se": round(cfg["se"], 5),
            "samples_multiplier": cfg["samples"],
            "expected_accept_rate": round(rate, 4),
            "expected_accepts_per_53_draws": round(rate * len(pis), 1),
            "gate_seconds": round(cost, 0),
            "accepts_per_gate_hour": round(rate * 3600 / cost, 2),
            "false_accept_prob_at_true_1.00": round(norm_sf((cfg["bar"] - 1.0) / cfg["se"]), 5),
        }

    summary = {
        "draws": len(pis),
        "mean_pi": round(mean, 4),
        "var_obs": round(var_obs, 6),
        "var_noise": round(var_noise, 6),
        "var_true_implied": round(var_true, 6),
        "true_pi_sd_implied": round(math.sqrt(var_true), 4),
        "shrink_factor": round(shrink, 3),
        "observed_accept_rate": round(sum(1 for d in rows if d["decision"] == "accepted") / len(rows), 4),
        "designs": table,
        "note": "var_noise from 101001 (SE 0.01081 of a 4-round pi). Per-draw acceptance uses the shrunk true effect; the current design's expected rate should land near the observed rate.",
    }
    json.dump({"summary": summary, "true_effects": [round(t, 4) for t in true_est]}, open(OUT, "w"), indent=2, sort_keys=True)
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
