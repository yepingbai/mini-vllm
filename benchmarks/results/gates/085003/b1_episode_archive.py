"""082007 read b1's variance as an ~16 s contention *episode* (a run of slow windows
that recovers), from single-process probes.  Does the same shape exist in the real
gate archive?  58 gate directories carry raw.json, which keeps every sample in
measurement order per arm and case -- so episodes are visible as runs of
consecutive low samples, and their persistence as lag-1/lag-2 autocorrelation.

For each archived run, arm and case this reports
  * per-sample log-sd, pair-of-2 log-sd (the gate's round estimator), lag-1/2 autocorr,
  * the longest run of consecutive samples below the arm's own median,
  * how much of the per-sample variance a 3-sample median removes.
Aggregated over runs: b1 vs b8 vs prefill.  If b1's episodes are real, b1 must show
clearly higher lag-1 autocorrelation and longer low-runs than the GEMM-bound cases.
"""
import glob, json, math, statistics

def logdev(v):
    lv = [math.log(x) for x in v]
    m = statistics.fmean(lv)
    return [x - m for x in lv]

def sd(v):
    return statistics.pstdev(v) if len(v) > 1 else None

def ac(d, lag):
    n = len(d)
    if n <= lag + 1:
        return None
    mu = statistics.fmean(d)
    num = sum((d[i] - mu) * (d[i + lag] - mu) for i in range(n - lag))
    den = sum((x - mu) ** 2 for x in d)
    return num / den if den else None

def longest_low_run(v):
    med = statistics.median(v)
    best = cur = 0
    for x in v:
        cur = cur + 1 if x < med else 0
        best = max(best, cur)
    return best

def med3_sd(v):
    if len(v) < 3:
        return None
    groups = [statistics.median(v[i:i + 3]) for i in range(0, len(v) - 2, 3)]
    return sd(logdev(groups)) if len(groups) > 1 else None

rows = []
for path in sorted(glob.glob("benchmarks/results/gates/*/raw.json")):
    run = path.split("/")[-2]
    try:
        raw = json.load(open(path))
    except Exception:
        continue
    for arm in ("baseline", "candidate"):
        for case in ("decode_b1", "decode_b8", "prefill_512"):
            samples = raw.get(arm, {}).get(case) or []
            key = "decode_tok_s" if case != "prefill_512" else "out_tok_s"
            v = [s.get(key) for s in samples]
            v = [x for x in v if isinstance(x, (int, float)) and x and x > 0]
            if len(v) < 6:
                continue
            d = logdev(v)
            pairs = [statistics.fmean(v[i:i + 2]) for i in range(0, len(v) - 1, 2)]
            rows.append({"run": run, "arm": arm, "case": case, "n": len(v),
                         "sample_sd": sd(d), "pair_sd": sd(logdev(pairs)) if len(pairs) > 1 else None,
                         "lag1": ac(d, 1), "lag2": ac(d, 2),
                         "low_run": longest_low_run(v),
                         "med3_sd": med3_sd(v)})

res = {"runs_scanned": len({r["run"] for r in rows}), "rows": len(rows), "per_case": {}}
for case in ("decode_b1", "decode_b8", "prefill_512"):
    sel = [r for r in rows if r["case"] == case]
    if not sel:
        continue
    def agg(key):
        vals = [r[key] for r in sel if isinstance(r[key], (int, float))]
        return {"n": len(vals), "median": round(statistics.median(vals), 3),
                "mean": round(statistics.fmean(vals), 3)}
    res["per_case"][case] = {
        "arms": len(sel),
        "sample_sd_pct": {"median": round(100 * statistics.median([r["sample_sd"] for r in sel]), 2)},
        "pair_sd_pct": {"median": round(100 * statistics.median([r["pair_sd"] for r in sel if r["pair_sd"]]), 2)},
        "lag1": agg("lag1"), "lag2": agg("lag2"), "low_run": agg("low_run"),
        "med3_sd_pct_median": round(100 * statistics.median([r["med3_sd"] for r in sel if r["med3_sd"]]), 2),
        "share_lag1_gt_0_4": round(sum(1 for r in sel if (r["lag1"] or 0) > 0.4) / len(sel), 3),
        "share_low_run_ge_3": round(sum(1 for r in sel if r["low_run"] >= 3) / len(sel), 3),
    }
json.dump({"summary": res, "rows": rows}, open("benchmarks/results/gates/085003/b1_episode_archive.json", "w"), indent=1)
print(json.dumps(res["per_case"], indent=1, ensure_ascii=False))
