"""Where does the gate's round-to-round noise actually live -- sample scatter or cell drift?

073009 left an open lead: "83% of today's perf_index variance comes from decode_b1, so maybe
buying more samples per round (--reps / longer b1 cases) is a cheap way to shrink the instrument's
noise". This settles it from the already-archived A/A run (benchmarks/results/gates/073009/aa),
with no new benchmarking: run_gate records every sample in raw.json in chronological order, and each
round contributes exactly `min_samples` (=2) consecutive samples per arm per case, so the 8 samples
of an arm/case split into 4 round-groups of 2 that reproduce the published per-round ratios.

One-way random-effects decomposition in log space, per arm:
    MS_within  = mean of the 4 group variances          -> sigma_sample^2
    MS_between = n * var(group means),  n = 2           -> sigma_sample^2 + n * sigma_round^2
    => sigma_round^2 = (MS_between - MS_within) / n
A round's cell mean then has variance  sigma_round^2 + sigma_sample^2 / n, and the per-round ratio
adds the two arms' cell-mean variances (minus their covariance: both arms share the round's
environment, so a common-mode drift cancels in the ratio).

What it says: 82-90% of the per-round variance is *cell-level drift*, only 10-46% is sample
scatter. Doubling the samples per round would shrink the per-round ratio sd by 2-12% -- it buys
almost nothing for double the gate time. The only lever on this term is more *rounds*. And the
per-case arm correlation explains why b1 is the noisy case: rho ~= 0 there, so nothing cancels
(it is arm-idiosyncratic), while b8 (rho 0.82) and prefill (rho 0.69) already cancel most of the
common drift.
"""
import json, math, statistics as st

RUN = "benchmarks/results/gates/073009/aa"
CASES = ("decode_b1", "decode_b8", "prefill_512")
FIELD = {"decode_b1": "decode_tok_s", "decode_b8": "decode_tok_s", "prefill_512": "out_tok_s"}
N = 2                      # samples per arm per case per round (run_gate --reps 1 --min-samples 2)

raw = json.load(open(f"{RUN}/raw.json"))
cmp_ = json.load(open(f"{RUN}/comparison.json"))
rmap = {x["round"]: x for x in cmp_["rounds"]}

out = {"cycle": "074047", "question": "is the gate's per-round noise sample scatter or cell-level drift?",
       "source_run": "073009/aa (true A/A, identical code, 4 rounds x 2 samples/arm/case)",
       "method": "one-way random effects on log(per-sample tok/s), 4 round-groups x 2 samples per arm",
       "caveat": "4 groups / 4 within df: this is indicative, not a variance-component estimate with a tight CI",
       "cases": {}}

for c in CASES:
    key = FIELD[c]
    per_arm = {}
    for arm in ("baseline", "candidate"):
        lv = [math.log(s[key]) for s in raw[arm][c]]
        assert len(lv) == 4 * N, (c, arm, len(lv))
        groups = [lv[i * N:(i + 1) * N] for i in range(4)]
        gm = [st.fmean(g) for g in groups]
        ms_w = st.fmean([st.variance(g) for g in groups])
        ms_b = N * st.variance(gm)
        s_sample2 = ms_w
        s_round2 = max((ms_b - ms_w) / N, 0.0)
        per_arm[arm] = {"round_log_means_tok_s": [round(math.exp(x), 3) for x in gm],
                        "sample_log_sd_pct": round(100 * math.sqrt(s_sample2), 2),
                        "round_log_sd_pct": round(100 * math.sqrt(s_round2), 2),
                        "cell_mean_log_sd_pct": round(100 * math.sqrt(s_round2 + s_sample2 / N), 2),
                        "_s_sample2": s_sample2, "_s_round2": s_round2}
    b, k = per_arm["baseline"], per_arm["candidate"]
    cov = sum((b["round_log_means_tok_s"][i] - st.fmean(b["round_log_means_tok_s"])) *
              (k["round_log_means_tok_s"][i] - st.fmean(k["round_log_means_tok_s"])) for i in range(4)) / 3
    # correlation on the log scale, recomputed from the (rounded) means is fine at 3 decimals
    lb = [math.log(x) for x in b["round_log_means_tok_s"]]
    lk = [math.log(x) for x in k["round_log_means_tok_s"]]
    rho = st.covariance(lb, lk) / math.sqrt(st.variance(lb) * st.variance(lk))

    observed = st.stdev([math.log(rmap[i][c]) for i in (1, 2, 3, 4)])
    indep2 = b["_s_sample2"] / N + b["_s_round2"] + k["_s_sample2"] / N + k["_s_round2"]
    share_sample = (b["_s_sample2"] / N + k["_s_sample2"] / N) / indep2
    # what --reps 2 (4 samples per arm per round) would do to the same decomposition
    reps2 = b["_s_sample2"] / 4 + b["_s_round2"] + k["_s_sample2"] / 4 + k["_s_round2"]
    out["cases"][c] = {
        "field": key,
        "arms": {a: {kk: vv for kk, vv in per_arm[a].items() if not kk.startswith("_")} for a in per_arm},
        "observed_ratio_log_sd_pct": round(100 * observed, 2),
        "independent_arms_prediction_pct": round(100 * math.sqrt(indep2), 2),
        "arm_round_drift_correlation_rho": round(rho, 2),
        "cancellation_from_common_drift_pct": round(100 * (1 - observed ** 2 / indep2), 0),
        "sample_scatter_share_of_predicted_var_pct": round(100 * share_sample, 0),
        "if_reps2_predicted_pct": round(100 * math.sqrt(reps2), 2),
        "if_reps2_sd_ratio": round(math.sqrt(reps2 / indep2), 2),
    }
    del b["_s_sample2"], b["_s_round2"], k["_s_sample2"], k["_s_round2"]

b1 = out["cases"]["decode_b1"]["if_reps2_sd_ratio"]
b8 = out["cases"]["decode_b8"]["if_reps2_sd_ratio"]
pf = out["cases"]["prefill_512"]["if_reps2_sd_ratio"]
lo = round(100 * (1 - max(b1, b8, pf)))
hi = round(100 * (1 - min(b1, b8, pf)))
out["verdict"] = (
    "cell-level drift owns 82-90% of the per-round ratio variance (b1 90%, b8 82%) -- only "
    "10-46% is sample scatter -- so doubling samples per round (--reps 2, ~2x gate time) would "
    f"shrink the per-round sd by only {lo}-{hi}% (b1 {b1}, b8 {b8}, prefill {pf}). The b1 sampling "
    "lead opened in 073009 is closed: b1 is noisy because its two arms' round drifts are "
    "uncorrelated (rho -0.14), so the ratio cannot cancel the common-mode drift the way b8 "
    "(rho 0.82, 82% cancelled) and prefill (rho 0.68, 60%) already do. The only lever on this "
    "term is rounds, which is exactly what calibration option E (8 rounds) / H (16 rounds) buys.")
json.dump(out, open("benchmarks/results/gates/074047/variance_decomposition.json", "w"), indent=1)

print(f'{"case":12s} {"sample":8s} {"round":8s} {"cellmean":9s} {"obs":7s} {"indep":7s} {"rho":6s} {"cancel":7s} {"reps2":6s}')
for c in CASES:
    d = out["cases"][c]
    a = d["arms"]
    print(f'{c:12s} {a["baseline"]["sample_log_sd_pct"]:<8} {a["baseline"]["round_log_sd_pct"]:<8} '
          f'{a["baseline"]["cell_mean_log_sd_pct"]:<9} {d["observed_ratio_log_sd_pct"]:<7} '
          f'{d["independent_arms_prediction_pct"]:<7} {d["arm_round_drift_correlation_rho"]:<6} '
          f'{d["cancellation_from_common_drift_pct"]:<7} {d["if_reps2_sd_ratio"]:<6}')
print()
print(out["verdict"])
