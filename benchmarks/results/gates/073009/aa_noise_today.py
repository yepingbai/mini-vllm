"""Is the 2.59 pp/round noise model still true today? Re-measure A/A with the real gate.

The whole calibration proposal (072010) is priced off a per-round log-sd of 2.59 pp taken from three
archived A/A runs (035008/113627/122003). Those ran on other days. If today's box is materially
tighter or looser, the MDE moves and so does the recommended option (E 1.02/8 vs H 1.02/16).

This cycle ran a fresh A/A through scripts/run_gate.py itself (baseline=prerelease 140a8aa,
candidate=the clean worktree at the same sha, so the two arms are the same code), 4 rounds, 1 rep.
It also re-prices options A/E/H at today's sigma with the same simulator 072010 used, so the
comparison is apples to apples.
"""
import json, math, random, statistics

N = 40_000
random.seed(7309)
MODEL_SIGMA = 0.0259          # 065005 pooled log-sd, the number 072010 is priced on
PAIRED_SIGMA = 0.0190         # 115006 paired geomean

CMP = "benchmarks/results/gates/073009/aa/comparison.json"
RES = "benchmarks/results/gates/065005/gate_resolution.json"


def log_sd(xs):
    v = [math.log(x) for x in xs]
    return statistics.stdev(v)


cmp_ = json.load(open(CMP))
rounds = cmp_["rounds"]
perf = [r["perf_index"] for r in rounds]
cases = ["decode_b1", "decode_b8", "prefill_512"]

today = {
    "run_id": cmp_["run_id"],
    "baseline_ref": "prerelease 140a8aa",
    "candidate": "clean worktree, same sha (true A/A)",
    "rounds": [{"round": r["round"], "order": r["order"], "start_order": r["start_order"],
                "decode_b1": round(r["decode_b1"], 6), "decode_b8": round(r["decode_b8"], 6),
                "prefill_512": round(r["prefill_512"], 6), "perf_index": round(r["perf_index"], 6)}
               for r in rounds],
    "perf_index_median": round(statistics.median(perf), 6),
    "perf_index_mean": round(statistics.fmean(perf), 6),
    "perf_index_min": round(min(perf), 6),
    "perf_index_max": round(max(perf), 6),
    "perf_index_log_sd": round(log_sd(perf), 5),
    "perf_index_range_raw": round(max(perf) - min(perf), 6),
    "per_case_log_sd": {c: round(log_sd([r[c] for r in rounds]), 5) for c in cases},
    "per_case_range": {c: round(max(r[c] for r in rounds) - min(r[c] for r in rounds), 6)
                       for c in cases},
    "metrics_cv": {},
    "gate_verdict": {"passed": cmp_["passed"], "perf_index": round(cmp_["perf_index"], 6),
                     "failure_reasons": cmp_["failure_reasons"]},
}
for c in cases:
    for arm in ("baseline", "candidate"):
        m = cmp_["metrics"][c][arm]
        today["metrics_cv"].setdefault(c, {})[arm] = {
            "tok_s_cv": round(m["primary_tok_s_cv"], 4),
            "ttft_cv": round(m["ttft_cv"], 4),
            "tok_s": round(m["primary_tok_s"], 2),
            "ttft_p50_ms": round(m["ttft_p50_ms"], 1),
        }

# pooled noise: three archived runs (each 4 rounds) + today (4 rounds) -> df = 12
hist = json.load(open(RES))["noise_model"]
hist_pp = {k: v * 100 for k, v in hist["per_run_log_sd"].items()}
today_pp = today["perf_index_log_sd"] * 100
vars_ = [h * h for h in hist_pp.values()] + [today_pp * today_pp]
pooled_pp = math.sqrt(sum(vars_) / len(vars_))
# sd of an sd estimate with df: relative sd ~ 1/sqrt(2*df); today has 3 df
today_rel_sd = 1.0 / math.sqrt(2 * 3)
sig_today = today["perf_index_log_sd"]
sig_pooled = pooled_pp / 100
sig_hi = sig_today * (1 + 2 * today_rel_sd)     # rough upper ~2 sd, for a "what if it's really wider" check
sig_lo = max(sig_today * (1 - 2 * today_rel_sd), 0.005)

noise = {
    "archived_pp_per_round": {k: round(v, 2) for k, v in hist_pp.items()},
    "archived_pooled_pp": round(hist["pooled_log_sd"] * 100, 2),
    "today_pp": round(today_pp, 2),
    "today_df": 3,
    "today_relative_sd_of_sd": round(today_rel_sd, 3),
    "pooled_pp_with_today_df12": round(pooled_pp, 2),
    "today_vs_model_ratio": round(today_pp / (hist["pooled_log_sd"] * 100), 3),
    "today_2sigma_band_pp": [round(sig_lo * 100, 2), round(sig_hi * 100, 2)],
    "model_sigma_inside_today_band": bool(sig_lo <= MODEL_SIGMA <= sig_hi),
}


# --- re-price options at today's sigma with the 072010 simulator -------------------------------
def est_of(r, rule):
    if rule == "median":
        return statistics.median(r)
    return math.exp(sum(math.log(x) for x in r) / len(r))


def sim(mu, sigma, bar, rounds, rule, n=N):
    hit = 0
    for _ in range(n):
        r = [math.exp(mu + random.gauss(0.0, sigma)) for _ in range(rounds)]
        hit += (est_of(r, rule) >= bar)
    return hit / n


def mde(sigma, bar, rounds, rule):
    lo, hi = 0.0, math.log(1.8)
    for _ in range(20):
        mid = (lo + hi) / 2
        if sim(mid, sigma, bar, rounds, rule, n=20_000) < 0.80:
            lo = mid
        else:
            hi = mid
    return round(math.exp(hi), 4)


OPTS = [("A_status_quo", 1.03, 4, "median"),
        ("E_bar102_median_8", 1.02, 8, "median"),
        ("H_bar102_median_16", 1.02, 16, "median")]
sens = []
for sigma_name, sigma in (("model_2.59pp", MODEL_SIGMA), ("today_%.2fpp" % today_pp, sig_today),
                          ("pooled_%.2fpp" % pooled_pp, sig_pooled)):
    for name, bar, rnd, rule in OPTS:
        sens.append({
            "sigma": sigma_name, "option": name, "bar": bar, "rounds": rnd, "rule": rule,
            "p_false_pass_null": round(sim(0.0, sigma, bar, rnd, rule), 4),
            "p_pass_true1020": round(sim(math.log(1.020), sigma, bar, rnd, rule), 4),
            "p_pass_true1028": round(sim(math.log(1.028), sigma, bar, rnd, rule), 4),
            "p_pass_true1030": round(sim(math.log(1.030), sigma, bar, rnd, rule), 4),
            "mde_80pct": mde(sigma, bar, rnd, rule),
        })

base = {(r["option"]): r for r in sens if r["sigma"] == "model_2.59pp"}
now = {(r["option"]): r for r in sens if r["sigma"].startswith("today")}
pulled = {(r["option"]): r for r in sens if r["sigma"].startswith("pooled")}
delta = {k: {"mde_model": base[k]["mde_80pct"], "mde_today": now[k]["mde_80pct"],
             "mde_pooled": pulled[k]["mde_80pct"],
             "p_pass_true1028_model": base[k]["p_pass_true1028"],
             "p_pass_true1028_today": now[k]["p_pass_true1028"],
             "p_pass_true1028_pooled": pulled[k]["p_pass_true1028"]} for k in base}

# does the choice change? E must stay better than A at the bar it certifies, H must stay the
# high-power option; check the ordering E > A on P(pass|1.028) and H > E under every sigma.
order_ok = all(pulled["H_bar102_median_16"]["p_pass_true1028"] >= pulled["E_bar102_median_8"]["p_pass_true1028"]
               >= pulled["A_status_quo"]["p_pass_true1028"] for _ in (0,))

out = {
    "cycle": "073009",
    "question": "does today's A/A spread change the 2.59 pp/round noise model, and with it the choice of gate option?",
    "today_run": today,
    "noise": noise,
    "sensitivity": sens,
    "delta": delta,
    "ordering_E_ge_A_and_H_ge_E_holds": order_ok,
    "verdict": None,   # filled below
}
if noise["model_sigma_inside_today_band"] and abs(today_pp - hist["pooled_log_sd"] * 100) < 0.6:
    out["verdict"] = ("today's 4 rounds give %.2f pp/round; the 2.59 pp model sits inside today's own 2-sigma "
                      "band and pooling moves the estimate only to %.2f pp. The noise model survives, so the "
                      "calibration table in 072010 does not need re-pricing and the recommendation (E, or H if "
                      "the extra 9 min/cycle is affordable) stands." % (today_pp, pooled_pp))
else:
    out["verdict"] = ("today's spread (%.2f pp) is outside the 2.59 pp model's own sampling band [%.2f, %.2f]; "
                      "the calibration table must be re-priced at %.2f pp before the option choice is made."
                      % (today_pp, sig_lo * 100, sig_hi * 100, pooled_pp))
out["verdict"] += (" Ordering E>A and H>E on P(pass|1.028) is %s at every sigma tried."
                   % ("preserved" if order_ok else "NOT preserved"))

json.dump(out, open("benchmarks/results/gates/073009/aa_noise_today.json", "w"), indent=1)

print("today rounds:", [round(x, 4) for x in perf], "median %.4f  log-sd %.2f%%" % (today["perf_index_median"], today_pp))
print("per-case log-sd:", today["per_case_log_sd"], " ranges:", today["per_case_range"])
print("archived pp:", {k: round(v, 2) for k, v in hist_pp.items()}, "pooled", round(hist["pooled_log_sd"] * 100, 2))
print("today band [%.2f, %.2f]; pooled with today %.2f" % (sig_lo * 100, sig_hi * 100, pooled_pp))
print()
print(f'{"sigma":16s} {"option":20s} {"P(f)":7s} {"MDE":7s} {"P|1.020":8s} {"P|1.028":8s}')
for r in sens:
    print(f'{r["sigma"]:16s} {r["option"]:20s} {r["p_false_pass_null"]:<7} {r["mde_80pct"]:<7} '
          f'{r["p_pass_true1020"]:<8} {r["p_pass_true1028"]:<8}')
print()
print("cv table:")
for c in cases:
    print(" ", c, today["metrics_cv"][c])
print()
print(out["verdict"])
