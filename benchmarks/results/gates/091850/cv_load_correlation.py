"""Can host load predict the CV ceiling trip?  (admission-rule calibration)

`090007` measured that the `--max-cv 0.08` ceiling rejects ~30% of gate draws and
that the rate does not move with `--rounds` (0.294/0.300/0.305 for R=4/8/16).
The only remaining way to cut that waste is to not spend the draw when the host
is in a bad state.  This script asks whether the archive can tell, from
information available *before* the window opens (or at its close), when a draw is
going to trip.

Signal candidates (no new measurement needed):
  * level      L1 = loadavg[0]        -- the box's absolute load
  * spike      L1/L15                 -- box got busier inside the window
  * 5-min ramp L5/L15

Outcome: max pooled CV over every (case, side, stat) and whether it exceeds
0.08, computed exactly as `decide()` does on `comparison["metrics"].

Read-only.  Writes only its own JSON next to itself.
"""

import glob
import json
import os
import statistics as st

ROOT = "/data/home/lucasbai/code/mini-vllm"
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "cv_load_correlation.json")
CV_LIMIT = 0.08
CASES = ("decode_b1", "decode_b8", "prefill_512")


def load_runs():
    runs = []
    for p in sorted(glob.glob(os.path.join(ROOT, "benchmarks/results/gates/*/comparison.json"))):
        d = json.load(open(p))
        m = d.get("metrics") or {}
        if not all(k in m for k in CASES):
            continue
        prov = d.get("provenance") or {}
        end = prov.get("env_end") or d.get("loadavg")
        start = prov.get("env_start")
        if not end or len(end) < 3:
            continue
        cvs = {}
        for case in CASES:
            for side in ("baseline", "candidate"):
                it = m[case].get(side) or {}
                for key in ("primary_tok_s_cv", "ttft_cv"):
                    v = it.get(key)
                    if v is not None:
                        cvs[f"{case}.{side}.{key}"] = float(v)
        worst = max(cvs.items(), key=lambda kv: kv[1]) if cvs else (None, 0.0)
        runs.append({
            "run_id": d.get("run_id"),
            "perf_index": d.get("perf_index"),
            "passed": d.get("passed"),
            "L1": float(end[0]), "L5": float(end[1]), "L15": float(end[2]),
            "L1_start": float(start[0]) if start else None,
            "spike": float(end[0]) / float(end[2]) if end[2] > 0 else None,
            "ramp": float(end[1]) / float(end[2]) if end[2] > 0 else None,
            "max_cv": worst[1], "worst_key": worst[0],
            "cv_breach": worst[1] > CV_LIMIT,
            "n_breach": sum(1 for v in cvs.values() if v > CV_LIMIT),
            "cvs": cvs,
        })
    return runs


def spearman(xs, ys):
    def rank(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        i = 0
        while i < len(order):
            j = i
            while j + 1 < len(order) and v[order[j + 1]] == v[order[i]]:
                j += 1
            for k in range(i, j + 1):
                r[order[k]] = (i + j) / 2.0 + 1
            i = j + 1
        return r
    rx, ry = rank(xs), rank(ys)
    mx, my = st.mean(rx), st.mean(ry)
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    den = (sum((a - mx) ** 2 for a in rx) * sum((b - my) ** 2 for b in ry)) ** 0.5
    return num / den if den else None


def buckets(runs, key, edges):
    out = []
    for lo, hi in edges:
        sel = [r for r in runs if r[key] is not None and lo <= r[key] < hi]
        if not sel:
            continue
        out.append({
            "range": f"[{lo},{hi})", "n": len(sel),
            "breach_rate": round(sum(r["cv_breach"] for r in sel) / len(sel), 3),
            "median_max_cv": round(st.median([r["max_cv"] for r in sel]), 4),
        })
    return out


def admission_table(runs, key, thresh, rule):
    """rule='<' : admit when key < thresh (low load is good)."""
    if rule == "<":
        admitted = [r for r in runs if r[key] is not None and r[key] < thresh]
    else:
        admitted = [r for r in runs if r[key] is not None and r[key] >= thresh]
    if not admitted:
        return None
    return {
        "rule": f"{key} {rule} {thresh}",
        "admitted": len(admitted),
        "admit_share": round(len(admitted) / len(runs), 3),
        "breach_rate_kept": round(sum(r["cv_breach"] for r in admitted) / len(admitted), 3),
        "breaches_kept": sum(r["cv_breach"] for r in admitted),
        "breaches_total": sum(r["cv_breach"] for r in runs),
    }


def main():
    runs = load_runs()
    n = len(runs)
    br = sum(r["cv_breach"] for r in runs)
    out = {
        "n_runs": n,
        "base_breach_rate": round(br / n, 3),
        "runs": runs,
    }
    print(f"runs={n}  base CV-breach rate={br/n:.3f}  ({br}/{n})\n")

    for key in ("L1", "spike", "ramp"):
        xs = [r[key] for r in runs if r[key] is not None]
        ys = [r["max_cv"] for r in runs if r[key] is not None]
        rho = spearman(xs, ys)
        out[f"spearman_{key}_vs_maxcv"] = round(rho, 3) if rho is not None else None
        print(f"spearman({key}, max_cv) = {rho:+.3f}" if rho is not None else f"{key}: n/a")

    print("\nmax_cv breach rate by L1 (absolute loadavg[0] at close):")
    edges = [(0, 4), (4, 8), (8, 12), (12, 14), (14, 16), (16, 20), (20, 99)]
    b1 = buckets(runs, "L1", edges)
    out["by_L1"] = b1
    for b in b1:
        print(f"  L1 {b['range']:>9}  n={b['n']:>2}  breach={b['breach_rate']:.3f}  median max_cv={b['median_max_cv']:.3f}")

    print("\nmax_cv breach rate by spike (L1/L15):")
    edges = [(0, 0.9), (0.9, 1.1), (1.1, 1.3), (1.3, 1.5), (1.5, 2.0), (2.0, 99)]
    bs = buckets(runs, "spike", edges)
    out["by_spike"] = bs
    for b in bs:
        print(f"  spike {b['range']:>9}  n={b['n']:>2}  breach={b['breach_rate']:.3f}  median max_cv={b['median_max_cv']:.3f}")

    print("\nadmission rules (drop the draw when the rule says 'bad host'):")
    tbl = []
    for t in (13, 14, 15, 16):
        r = admission_table(runs, "L1", t, ">=")
        if r:
            tbl.append(r)
            print(f"  admit if L1 >= {t}: keeps {r['admitted']:>2}/{n} ({r['admit_share']:.0%}), "
                  f"breach {r['breach_rate_kept']:.3f}, breaches kept {r['breaches_kept']}/{r['breaches_total']}")
    for t in (1.1, 1.2, 1.3):
        r = admission_table(runs, "spike", t, "<")
        if r:
            tbl.append(r)
            print(f"  admit if spike < {t}: keeps {r['admitted']:>2}/{n} ({r['admit_share']:.0%}), "
                  f"breach {r['breach_rate_kept']:.3f}, breaches kept {r['breaches_kept']}/{r['breaches_total']}")
    out["admission_rules"] = tbl

    # which (case,side,stat) breaches carry the rate
    from collections import Counter
    c = Counter()
    for r in runs:
        for k, v in r["cvs"].items():
            if v > CV_LIMIT:
                c[k] += 1
    out["breach_counts_by_key"] = dict(c.most_common())
    print("\nwhich check trips (count over runs):")
    for k, v in c.most_common(8):
        print(f"  {v:>2}  {k}")

    with open(OUT, "w") as f:
        json.dump(out, f, indent=1, ensure_ascii=False)
    print("\nwrote", OUT)


if __name__ == "__main__":
    main()
