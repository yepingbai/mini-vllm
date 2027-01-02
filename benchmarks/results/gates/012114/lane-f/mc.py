"""Lane F decision envelope: Monte Carlo of the shipped 4-round gate on archived A/A null.
Read-only reuse of benchmarks/results/gates/aa_calibration/summary.json; no repo writes."""
import json, math, random, statistics

SUMMARY = "/data/home/lucasbai/code/mini-vllm/benchmarks/results/gates/aa_calibration/summary.json"
s = json.load(open(SUMMARY))
CASES = ("decode_b1", "decode_b8", "prefill_512")
FLOOR = {"decode_b1": 0.98, "decode_b8": 0.98, "prefill_512": 0.95}
# per-case null level (archived rho means) and run-level sd (archived rho sd, n=4)
M = {"decode_b1": 1.0220967623496136, "decode_b8": 0.9935527279338923, "prefill_512": 1.0002168924917183}
S_RUN = {"decode_b1": 0.0091853759686157, "decode_b8": 0.05074225115837757, "prefill_512": 0.004387947728532353}
# within-run per-round log-sd, df-weighted over the 4 archived same-sha runs
S_ROUND = {}
for c in CASES:
    ss = 0.0; df = 0
    for r in s["runs_detail"]:
        lg = [math.log(x) for x in r["cases"][c]["per_round_ratio"]]
        m = statistics.fmean(lg); ss += sum((x - m) ** 2 for x in lg); df += len(lg) - 1
    S_ROUND[c] = math.sqrt(ss / df)
BAR, ROUNDS = 1.03, 4
CV_CLEAR = 8.0 / 15.0          # archived 15-draw A/A census: 7/15 triggered the CV guard
M_INDEX = math.exp(sum(math.log(M[c]) for c in CASES) / 3)
N = 300_000

def run_trial(mult, rng, rounds=ROUNDS, bar=BAR, cv_clear=CV_CLEAR):
    """mult: per-case true multiplier dict. Returns (pooled_index, passed, idx_only_passed)."""
    run_off = {c: rng.gauss(0.0, S_RUN[c]) for c in CASES}
    logs = {c: [] for c in CASES}
    for _ in range(rounds):
        for c in CASES:
            logs[c].append(math.log(M[c]) + math.log(mult[c]) + run_off[c] + rng.gauss(0.0, S_ROUND[c]))
    pooled = {c: math.exp(statistics.fmean(logs[c])) for c in CASES}
    idx = math.exp(sum(math.log(pooled[c]) for c in CASES) / 3)
    rnd = [math.exp(sum(math.log(math.exp(x)) for x in vals) / 3) for vals in
           zip(*[logs[c] for c in CASES])]
    ok = (idx >= bar) and (statistics.median(rnd) > 1.0) and all(pooled[c] >= FLOOR[c] for c in CASES)
    return idx, (ok and rng.random() < cv_clear), ok

def pass_rate(mult, trials=N, seed=1, cv_clear=CV_CLEAR):
    rng = random.Random(seed); hit = 0; idxok = 0
    for _ in range(trials):
        _, p, o = run_trial(mult, rng, cv_clear=cv_clear); hit += p; idxok += o
    return hit / trials, idxok / trials

def uni(x):           # true index X, applied identically to all three cases
    e = x / M_INDEX
    return {c: e for c in CASES}

def mde(target, cv_clear=CV_CLEAR, lo=1.00, hi=1.20):
    for _ in range(26):
        mid = (lo + hi) / 2
        if pass_rate(uni(mid), 60_000, seed=7, cv_clear=cv_clear)[0] < target:
            lo = mid
        else:
            hi = mid
    return hi

out = {"inputs": {"M_index": M_INDEX, "S_ROUND": S_ROUND, "S_RUN": S_RUN,
                  "total_index_sd_pct": None, "cv_clear": CV_CLEAR}}
# implied total sd of the run-level index statistic
var = sum((S_RUN[c] ** 2 + (S_ROUND[c] / 2) ** 2) for c in CASES) / 9.0
out["inputs"]["total_index_sd_pct"] = math.sqrt(var) * 100

grid = [1.000, 1.010, 1.020, 1.030, 1.040, 1.045, 1.050, 1.056, 1.060, 1.070, 1.080]
rows = []
for x in grid:
    p, o = pass_rate(uni(x), N, seed=11)
    rows.append({"true_index": x, "p_pass_shipped": round(p, 4), "p_pass_index_and_floors_only": round(o, 4)})
out["curve"] = rows
out["mde50_shipped"] = round(mde(0.50), 4)
out["mde80_shipped"] = round(mde(0.80), 4)
out["mde50_instrument"] = round(mde(0.50, cv_clear=1.0), 4)
out["mde80_instrument"] = round(mde(0.80, cv_clear=1.0), 4)

# stacking: two cases each moved by 1.045 vs a single case carrying the same index lift
st = {}
rel = 1.045 * 1.045                      # index lift from two legs at 1.045 = rel**(1/3)
st["two_leg_index_lift"] = round(rel ** (1 / 3), 4)
for name, pair in (("b1+b8", ("decode_b1", "decode_b8")), ("b1+prefill", ("decode_b1", "prefill_512")),
                   ("b8+prefill", ("decode_b8", "prefill_512"))):
    mult = {c: (1.045 if c in pair else 1.0) for c in CASES}
    p, o = pass_rate(mult, N, seed=23)
    st[name] = {"p_pass_shipped": round(p, 4), "p_pass_index_only": round(o, 4),
                "true_index": round(M_INDEX * rel ** (1 / 3), 4)}
# single clean leg (b1, lowest noise) carrying the same index lift: ratio = 1.045*1.045
mult = {c: (rel if c == "decode_b1" else 1.0) for c in CASES}
p, o = pass_rate(mult, N, seed=23)
st["single_b1_leg_same_index"] = {"b1_ratio": round(rel, 4), "p_pass_shipped": round(p, 4),
                                  "p_pass_index_only": round(o, 4),
                                  "true_index": round(M_INDEX * rel ** (1 / 3), 4)}
# all three legs at 1.045 (index lift = 1.045 exactly)
mult = {c: 1.045 for c in CASES}
p, o = pass_rate(mult, N, seed=23)
st["three_legs_1.045"] = {"p_pass_shipped": round(p, 4), "p_pass_index_only": round(o, 4),
                          "true_index": round(M_INDEX * 1.045, 4)}
out["stacking"] = st
json.dump(out, open("/data/home/lucasbai/dsh_output/012114/lane-f/mc_out.json", "w"), indent=1)
print(json.dumps(out, indent=1))
