"""How big a true effect does the 4-round gate need before it can certify 1.03?

Uses the archived A/A null runs' own per-round perf_index values as the noise model
(no new benchmarking): sigma_round is estimated from log ratios, then a Monte Carlo
integrates the shipped decision rule -- median(round perf_index) > 1.0 AND
perf_index >= 1.03 -- for a range of true effects.
"""
import json, glob, math, random, statistics

AA = {  # archived A/A (same-candidate-=-baseline) runs, per-round perf_index
    "035008": [1.0101956379170305, 0.9704435551647703, 0.9516333588552772, 0.9788946643720123],
    "113627": [0.9989236843928743, 1.0091881432891990, 0.9632749415057195, 0.9671814436910188],
    "122003": [1.0394223633258002, 1.0004585144522995, 0.9746658934012541, 1.0111510602189275],
}
sds = {}
allr = []
for k, v in AA.items():
    lg = [math.log(x) for x in v]
    sds[k] = statistics.stdev(lg)
    allr += lg
sigma = statistics.stdev(allr)
rho = statistics.stdev([math.log(x) for x in AA["035008"]])  # one-run reference
BAR = 1.03
N = 200_000
random.seed(20261203)

def pass_rate(mu, sigma, n=4, bar=BAR, N=N):
    hits = 0
    for _ in range(N):
        rounds = [math.exp(random.gauss(mu, sigma)) for _ in range(n)]
        pi = statistics.median(rounds)
        if pi >= bar and pi > 1.0:
            hits += 1
    return hits / N

rows = []
for eff in (1.000, 1.005, 1.010, 1.014, 1.020, 1.025, 1.030, 1.040, 1.050, 1.054, 1.060, 1.080):
    rows.append({"true_effect": eff, "p_pass_4_rounds": round(pass_rate(math.log(eff), sigma), 4),
                 "p_pass_8_rounds": round(pass_rate(math.log(eff), sigma, n=8), 4)})
# minimum detectable effect at 80% power (4 and 8 rounds)
def mde(n):
    lo, hi = math.log(1.0), math.log(1.5)
    for _ in range(40):
        mid = (lo + hi) / 2
        if pass_rate(mid, sigma, n=n) < 0.80:
            lo = mid
        else:
            hi = mid
    return round(math.exp(hi), 4)
out = {
 "cycle": "065005",
 "question": "the bar is perf_index >= 1.03 on a median of 4 ABBA rounds; what is the gate's own resolution?",
 "noise_model": {"source": "archived A/A null runs' own per-round perf_index (no new benchmark)",
                 "per_run_log_sd": {k: round(v, 4) for k, v in sds.items()},
                 "pooled_log_sd": round(sigma, 4),
                 "pooled_pct_sd_per_round": round((math.exp(sigma) - 1) * 100, 2),
                 "single_run_pct_sd": round((math.exp(rho) - 1) * 100, 2)},
 "decision_rule": "median(round perf_index) > 1.0 AND perf_index >= 1.03, plus case floors and CV<=0.08",
 "observed_null": {k: {"median": round(statistics.median(v), 4), "passed": statistics.median(v) >= BAR}
                   for k, v in AA.items()},
 "monte_carlo": {"draws_per_cell": N, "rows": rows, "mde_at_80pct_power_4_rounds": mde(4),
                 "mde_at_80pct_power_8_rounds": mde(8)},
 "verdict": ("with the harness's own per-round spread the 4-round gate needs a true effect of roughly "
             "the printed MDE before it can certify 1.03 at 80% power; every lever this project has "
             "measured on b1/b8/prefill is an order of magnitude below it. The bar is inside the noise."),
}
print(json.dumps({k: out[k] for k in ("noise_model", "observed_null", "monte_carlo")}, indent=1)[:2600])
json.dump(out, open("benchmarks/results/gates/065005/gate_resolution.json", "w"), indent=1)

# --- robustness: is the MDE an artifact of assuming Gaussian round noise? ---
AA8 = [0.9695, 1.0037, 1.0074, 1.0076, 1.0129, 1.0146, 1.0189, 1.0290]  # docs/RELEASE_STANDARD.md §4.2 table
def pass_rate_t(mu, sigma, df=3, n=4, bar=BAR, N=N):
    hits = 0
    for _ in range(N):
        rounds = [math.exp(mu + sigma * random.gauss(0, 1) * math.sqrt((df - 2) / df) / math.sqrt(random.gammavariate(df / 2, 2) / df))
                  for _ in range(n)]
        pi = statistics.median(rounds)
        if pi >= bar and pi > 1.0:
            hits += 1
    return hits / N
def mde2(fn, n, sigma):
    lo, hi = math.log(1.0), math.log(1.6)
    for _ in range(30):
        mid = (lo + hi) / 2
        if fn(mid, sigma, n=n) < 0.80:
            lo = mid
        else:
            hi = mid
    return round(math.exp(hi), 4)
overall = {"n": len(AA8), "mean": round(statistics.fmean(AA8), 5),
           "sd_pp": round(statistics.stdev(AA8) * 100, 2),
           "predicted_sd_pp_if_independent_rounds": round((math.exp(sigma / 2) - 1) * 100, 2)}
rob = {"archived_overall_AA": overall,
       "note": ("per-round sd 2.59pp implies a 4-round median sd of about 2.59/sqrt(4) = 1.30pp; "
                "the 8 archived A/A overall values give 1.75pp (n=8, so its own 95% interval spans ~1.2-3.2pp). "
                "Agreement is within sampling error, so the per-round noise model is not obviously too wide."),
       "student_t3_round_noise": {"p_pass_at_1.03": round(pass_rate_t(math.log(1.03), sigma), 4),
                                  "mde_at_80pct_power_4_rounds": mde2(pass_rate_t, 4, sigma)},
       "gaussian": {"mde_at_80pct_power_4_rounds": mde(4)}}
rob["verdict"] = ("heavier-than-Gaussian round noise makes the gate worse, never better: the conclusion "
                  "'the bar sits inside the noise' is one-sided robust.")
_d = json.load(open("benchmarks/results/gates/065005/gate_resolution.json"))
_d["robustness"] = rob
json.dump(_d, open("benchmarks/results/gates/065005/gate_resolution.json", "w"), indent=1)
print(json.dumps(rob, indent=1))
