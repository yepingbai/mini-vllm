"""Does the ABBA pairing already cancel the drift, and is the residual independent?

For every archived comparison.json, take the per-sample primary_tok_s lists for both arms
(8 samples/side = 4 rounds x 2 passes), work in log space, and split the dispersion:

  Var(log c) + Var(log b)   total arm dispersion (what an unpaired design carries)
  Var(log c - log b)        dispersion of the paired difference (what the gate carries)
  rho                       common-mode correlation between the arms

If rho is high, pairing already cancels host drift and more pairing buys nothing; the
residual then has to come from independent per-sample noise, which only more samples
(larger --reps) can shrink, at sqrt(k).
"""
import glob
import json
import math
import os
import statistics

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pairing_analysis.json")
CASES = ("decode_b8", "decode_b1", "prefill_512")


def var(xs):
    return statistics.variance(xs) if len(xs) > 1 else 0.0


def corr(xs, ys):
    n = min(len(xs), len(ys))
    xs, ys = xs[:n], ys[:n]
    mx, my = statistics.mean(xs), statistics.mean(ys)
    num = sum((a - mx) * (b - my) for a, b in zip(xs, ys))
    den = math.sqrt(sum((a - mx) ** 2 for a in xs) * sum((b - my) ** 2 for b in ys))
    return num / den if den else 0.0


def lag1(xs):
    if len(xs) < 4:
        return None
    a, b = xs[:-1], xs[1:]
    return corr(a, b)


def main():
    rows = []
    for path in sorted(glob.glob("benchmarks/results/gates/*/comparison.json")):
        try:
            d = json.load(open(path))
        except Exception:
            continue
        run = d.get("run_id") or os.path.basename(os.path.dirname(path))
        for case in CASES:
            m = (d.get("metrics") or {}).get(case)
            if not m:
                continue
            b = (m.get("baseline") or {}).get("primary_tok_s_values") or []
            c = (m.get("candidate") or {}).get("primary_tok_s_values") or []
            if len(b) < 4 or len(c) < 4:
                continue
            lb = [math.log(x) for x in b]
            lc = [math.log(x) for x in c]
            n = min(len(lb), len(lc))
            d_log = [lc[i] - lb[i] for i in range(n)]
            rows.append(
                {
                    "run_id": run,
                    "case": case,
                    "n_samples": n,
                    "var_log_baseline": var(lb),
                    "var_log_candidate": var(lc),
                    "var_paired_diff": var(d_log),
                    "rho_common_mode": corr(lb, lc),
                    "lag1_of_diff": lag1(d_log),
                    "sd_paired_diff": math.sqrt(var(d_log)),
                }
            )

    per_case = {}
    for case in CASES:
        sel = [r for r in rows if r["case"] == case]
        if not sel:
            continue
        unpaired = statistics.mean(r["var_log_baseline"] + r["var_log_candidate"] for r in sel)
        paired = statistics.mean(r["var_paired_diff"] for r in sel)
        rho = statistics.mean(r["rho_common_mode"] for r in sel)
        l1 = [r["lag1_of_diff"] for r in sel if r["lag1_of_diff"] is not None]
        per_case[case] = {
            "runs": len(sel),
            "mean_var_log_baseline": round(statistics.mean(r["var_log_baseline"] for r in sel), 6),
            "mean_var_log_candidate": round(statistics.mean(r["var_log_candidate"] for r in sel), 6),
            "mean_var_unpaired": round(unpaired, 6),
            "mean_var_paired_diff": round(paired, 6),
            "cancellation_factor": round(unpaired / paired, 2) if paired else None,
            "mean_rho": round(rho, 3),
            "mean_lag1_of_diff": round(statistics.mean(l1), 3) if l1 else None,
            "sd_of_paired_diff": round(math.sqrt(paired), 4),
        }

    # what more samples per round would buy, using the pooled per-sample sd
    pooled_sd = statistics.mean(
        math.sqrt(per_case[c]["mean_var_paired_diff"]) for c in per_case
    ) if per_case else None
    reps = {}
    for k in (1, 2, 4, 8):
        se = pooled_sd / math.sqrt(8 * k) if pooled_sd else None
        reps[str(k)] = {
            "se_of_run_mean": round(se, 4) if se else None,
            "mde_at_90pct_power": round((1.2816 + 1.6449) * se, 4) if se else None,
        }

    summary = {
        "gate_dirs_with_samples": len(rows),
        "per_case": per_case,
        "pooled_sd_of_paired_sample": round(pooled_sd, 4) if pooled_sd else None,
        "reps_scaling": reps,
        "note": "samples are paired by index across arms; the ABBA order means index i is not the same wall-clock slot for both arms, so rho is a lower bound on the true common-mode correlation.",
    }
    json.dump({"summary": summary, "rows": rows}, open(OUT, "w"), indent=2, sort_keys=True)
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
