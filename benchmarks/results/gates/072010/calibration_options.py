"""Cost/benefit of every way out of the resolution hole -- all from already-measured noise.

Two measured noise levels exist for this harness:
  * pooled-median estimator (shipped, scripts/run_gate.py): 2.59 pp per round (065005, from 035008/113627/122003)
  * per-round paired geomean (115006 estimator_comparison): 1.90 pp per round
Nothing here changes the harness; this prices each option so a human can choose one.
Model: true effect mu (log), per-round log noise sigma, decision = estimator(round perf_index) >= bar.
"""
import json, math, random, statistics
N = 90_000
random.seed(7210)
SD = {"shipped_median": 0.0259, "paired_geomean": 0.0190}

def est_of(r, rule):
    if rule == "median":
        return statistics.median(r)
    return math.exp(sum(math.log(x) for x in r) / len(r))     # paired geomean == log mean

def sim(mu, sigma, bar, rounds, rule, n=N):
    hit = 0
    for _ in range(n):
        r = [math.exp(mu + random.gauss(0.0, sigma)) for _ in range(rounds)]
        hit += (est_of(r, rule) >= bar)
    return hit / n

def mde(sigma, bar, rounds, rule):
    lo, hi = 0.0, math.log(1.8)
    for _ in range(24):
        mid = (lo + hi) / 2
        if sim(mid, sigma, bar, rounds, rule, n=30_000) < 0.80:
            lo = mid
        else:
            hi = mid
    return round(math.exp(hi), 4)

OPTS = [
    ("A_status_quo",       "shipped_median", 1.03, 4,  "median"),
    ("B_paired_4",         "paired_geomean", 1.03, 4,  "paired_geomean"),
    ("C_paired_8",         "paired_geomean", 1.03, 8,  "paired_geomean"),
    ("D_bar102_median_4",  "shipped_median", 1.02, 4,  "median"),
    ("E_bar102_median_8",  "shipped_median", 1.02, 8,  "median"),
    ("F_median_12",        "shipped_median", 1.03, 12, "median"),
    ("G_bar105_median_4",  "shipped_median", 1.05, 4,  "median"),
    ("H_bar102_median_16", "shipped_median", 1.02, 16, "median"),
    ("I_bar102_median_32", "shipped_median", 1.02, 32, "median"),
    ("J_paired_16",        "paired_geomean", 1.03, 16, "paired_geomean"),
]
LP = math.log
rows = []
for name, est, bar, rounds, rule in OPTS:
    s = SD[est]
    rows.append({"option": name, "estimator": est, "bar": bar, "rounds": rounds,
                 "p_false_pass_null": round(sim(0.0, s, bar, rounds, rule), 4),
                 "p_pass_true1028": round(sim(LP(1.028), s, bar, rounds, rule), 4),
                 "p_pass_true1020": round(sim(LP(1.020), s, bar, rounds, rule), 4),
                 "p_pass_true1014": round(sim(LP(1.014), s, bar, rounds, rule), 4),
                 "mde_80pct_power": mde(s, bar, rounds, rule),
                 "gate_minutes_est": round(1.5 + 1.15 * rounds, 1)})
out = {"cycle": "072010",
       "question": "which instrument change lets a 1.01-1.02 effect be certified without buying false passes?",
       "noise_models": {"shipped_median_pp_per_round": 2.59, "paired_geomean_pp_per_round": 1.90,
                        "sources": ["benchmarks/results/gates/065005/gate_resolution.json",
                                    "115006 estimator_comparison (pooled-median 2.6pp vs paired 1.9pp)"]},
       "measured_levers_pp": {"b1_best": 1.0277, "b8_best": 1.0278, "prefill_best": 1.0280,
                              "typical_single_variable": 1.003},
       "options": rows,
       "reading": ("MDE ~= bar + 0.84 * sd_of_estimator, so lowering the bar alone does not certify a smaller "
                   "effect: at 4 rounds every bar-1.02 option still needs ~1.03. Certifying what this box actually "
                   "produces (1.003-1.028) is a *sampling* purchase (rounds) plus, if affordable, the lower-variance "
                   "estimator; the bar only sets where the line is drawn, not how sharp it is.")}
print(f'{"option":20s} {"bar":5s} {"r":3s} {"P(f|null)":10s} {"MDE":7s} {"P|1.028":8s} {"P|1.020":8s} {"P|1.014":8s} {"min":5s}')
for r in rows:
    print(f'{r["option"]:20s} {r["bar"]:<5} {r["rounds"]:<3} {r["p_false_pass_null"]:<10} {r["mde_80pct_power"]:<7} '
          f'{r["p_pass_true1028"]:<8} {r["p_pass_true1020"]:<8} {r["p_pass_true1014"]:<8} {r["gate_minutes_est"]:<5}')
json.dump(out, open("benchmarks/results/gates/072010/calibration_options.json", "w"), indent=1)
