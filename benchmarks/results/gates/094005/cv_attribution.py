"""Which field actually trips the --max-cv 0.08 ceiling?

`090007`/`091850` established that ~30% of draws are killed by the CV ceiling and
that the rate is a host-load property.  Neither asked *which of the six judged CV
fields* does the killing.  That matters because `run_gate.decide()` applies one
flat 0.08 ceiling to `primary_tok_s_cv` AND `ttft_cv` on BOTH sides of ALL three
cases -- including `prefill_512`, where `ttft` is the whole 876 ms first token
(a single long latency sample), not a throughput measurement.

If the prefill TTFT field is the binding one, then a large share of the 30% is a
definition artifact: the draw was killed by the noisiest quantity in the gate, one
that cannot be improved by any candidate code change.

Read-only: reads benchmarks/results/gates/*/comparison.json, writes own JSON.
"""

import glob
import json
import os
import statistics as st
from collections import Counter

ROOT = "/data/home/lucasbai/code/mini-vllm"
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "cv_attribution.json")
CV_LIMIT = 0.08
CASES = ("decode_b1", "decode_b8", "prefill_512")
FIELDS = ("primary_tok_s_cv", "ttft_cv")


def load():
    runs = []
    for p in sorted(glob.glob(os.path.join(ROOT, "benchmarks/results/gates/*/comparison.json"))):
        d = json.load(open(p))
        m = d.get("metrics") or {}
        if not all(k in m for k in CASES):
            continue
        prov = d.get("provenance") or {}
        end = prov.get("env_end") or d.get("loadavg")
        cells = {}
        for case in CASES:
            for side in ("baseline", "candidate"):
                it = m[case].get(side) or {}
                for f in FIELDS:
                    v = it.get(f)
                    if v is not None:
                        cells[f"{case}|{side}|{f}"] = float(v)
        if not cells:
            continue
        runs.append({
            "run_id": d.get("run_id"), "pi": d.get("perf_index"),
            "L1": float(end[0]) if end and len(end) >= 3 else None,
            "cells": cells,
            "max_cv": max(cells.values()),
            "argmax": max(cells, key=cells.get),
            "rounds_sig": tuple(round(r["perf_index"], 4)
                                for r in (d.get("rounds") or []) if r.get("perf_index") is not None),
        })
    return runs


def dedupe(runs):
    seen, keep = {}, []
    for r in runs:
        sig = (round(float(r["pi"]), 4) if r["pi"] is not None else None, r["rounds_sig"])
        if sig in seen:
            seen[sig]["dupes"].append(r["run_id"])
            continue
        r["dupes"] = []
        seen[sig] = r
        keep.append(r)
    return keep


def breach(r, limit=CV_LIMIT, ttft_extra=None, drop=()):
    """Would decide() flag this run?  `ttft_extra` = additional ceiling added to
    the flat limit for ttft fields; `drop` = (case|field) prefixes to ignore."""
    for k, v in r["cells"].items():
        case, _side, field = k.split("|")
        if any(k.startswith(p) for p in drop):
            continue
        lim = limit + (ttft_extra if field == "ttft_cv" and ttft_extra else 0.0)
        if v > lim:
            return True
    return False


def summary(name, runs, **kw):
    b = [r for r in runs if breach(r, **kw)]
    flipped = [r for r in runs if not breach(r, **kw) and breach(r)]
    return {
        "variant": name,
        "n": len(runs),
        "breaches": len(b),
        "rate": round(len(b) / len(runs), 3),
        "flipped_to_clean": len(flipped),
        "flipped_pi_ge_1_03": sum(1 for r in flipped if (r["pi"] or 0) >= 1.03),
        "flipped_pi_in_1_02_1_03": sum(1 for r in flipped if 1.02 <= (r["pi"] or 0) < 1.03),
        "flipped_max_pi": round(max([r["pi"] or 0 for r in flipped], default=0), 4),
        "flipped_runs": [{"run_id": r["run_id"], "pi": r["pi"], "max_cv": round(r["max_cv"], 4),
                          "argmax": r["argmax"]} for r in flipped],
    }


def main():
    runs = dedupe(load())
    for r in runs:
        r["breach"] = breach(r)
    out = {
        "n_dirs_after_dedupe": len(runs),
        "n_breaches": sum(r["breach"] for r in runs),
        "argmax_field_counts_all": dict(Counter(r["argmax"] for r in runs)),
        "argmax_field_counts_breaches": dict(Counter(r["argmax"] for r in runs if r["breach"])),
        "runs": runs,
    }
    print(f"runs={len(runs)}  breaches={out['n_breaches']}  "
          f"rate={out['n_breaches']/len(runs):.3f}")
    print("\nargmax cell over all runs:")
    for k, v in Counter(r["argmax"] for r in runs).most_common():
        print(f"  {k:46s} {v}")
    print("\nargmax cell among breaching runs:")
    for k, v in Counter(r["argmax"] for r in runs if r["breach"]).most_common():
        print(f"  {k:46s} {v}")

    # per (case, field): how often is it the binding cell, and its distribution
    per = {}
    for case in CASES:
        for f in FIELDS:
            vals = [r["cells"][f"{case}|candidate|{f}"] for r in runs
                    if f"{case}|candidate|{f}" in r["cells"]]
            per[f"{case}|candidate|{f}"] = {
                "n": len(vals),
                "median": round(st.median(vals), 4) if vals else None,
                "p90": round(sorted(vals)[int(0.9 * (len(vals) - 1))], 4) if vals else None,
                "max": round(max(vals), 4) if vals else None,
                "n_over_limit": sum(1 for v in vals if v > CV_LIMIT),
            }
    out["per_field"] = per
    print("\nper candidate-side field (n, median, p90, max, n>0.08):")
    for k, v in per.items():
        print(f"  {k:34s} n={v['n']:2d} med={v['median']:.4f} p90={v['p90']:.4f} "
              f"max={v['max']:.4f} over={v['n_over_limit']}")

    variants = [
        summary("A: shipped (all 6 cells, 0.08)", runs),
        summary("B: prefill judged on tok_s only", runs, drop=("prefill_512|baseline|ttft_cv",
                                                              "prefill_512|candidate|ttft_cv")),
        summary("C: ttft ceiling 0.10", runs, ttft_extra=0.02),
        summary("D: ttft ceiling 0.12", runs, ttft_extra=0.04),
        summary("E: prefill ttft ceiling 0.12 only (decode unchanged)", runs),
    ]
    # E needs a per-case variant: patch cells for prefill ttft before judging
    def breach_E(r):
        for k, v in r["cells"].items():
            lim = CV_LIMIT + (0.04 if k.startswith("prefill_512") and k.endswith("ttft_cv") else 0.0)
            if v > lim:
                return True
        return False
    e = [r for r in runs if breach_E(r)]
    flippedE = [r for r in runs if not breach_E(r) and breach(r)]
    variants[-1] = {"variant": "E: prefill ttft ceiling 0.12 only (decode unchanged)",
                    "n": len(runs), "breaches": len(e), "rate": round(len(e) / len(runs), 3),
                    "flipped_to_clean": len(flippedE),
                    "flipped_pi_ge_1_03": sum(1 for r in flippedE if (r["pi"] or 0) >= 1.03),
                    "flipped_pi_in_1_02_1_03": sum(1 for r in flippedE if 1.02 <= (r["pi"] or 0) < 1.03),
                    "flipped_max_pi": round(max([r["pi"] or 0 for r in flippedE], default=0), 4),
                    "flipped_runs": [{"run_id": r["run_id"], "pi": r["pi"],
                                      "max_cv": round(r["max_cv"], 4), "argmax": r["argmax"]}
                                     for r in flippedE]}
    out["variants"] = variants
    print("\nvariants (breaches out of %d):" % len(runs))
    for v in variants:
        print(f"  {v['variant']:52s} {v['breaches']:2d} ({v['rate']:.3f})  "
              f"flip={v['flipped_to_clean']:2d}  flip_pi>=1.03={v['flipped_pi_ge_1_03']}  "
              f"flip_pi[1.02,1.03)={v['flipped_pi_in_1_02_1_03']}  maxpi={v['flipped_max_pi']}")

    # load dependence of the prefill ttft field vs the decode tok_s fields
    hi = [r for r in runs if r["L1"] is not None and r["L1"] >= 10]
    lo = [r for r in runs if r["L1"] is not None and r["L1"] < 8]
    def med(rs, key):
        vs = [r["cells"][key] for r in rs if key in r["cells"]]
        return round(st.median(vs), 4) if vs else None
    out["load_split"] = {
        "L1_lt_8": {"n": len(lo), **{k: med(lo, k) for k in
                                     ("prefill_512|candidate|ttft_cv", "decode_b8|candidate|primary_tok_s_cv",
                                      "decode_b1|candidate|primary_tok_s_cv")}},
        "L1_ge_10": {"n": len(hi), **{k: med(hi, k) for k in
                                      ("prefill_512|candidate|ttft_cv", "decode_b8|candidate|primary_tok_s_cv",
                                       "decode_b1|candidate|primary_tok_s_cv")}},
    }
    print("\nmedian CV by load (prefill ttft vs decode tok_s):")
    print("  ", json.dumps(out["load_split"], ensure_ascii=False))
    json.dump(out, open(OUT, "w"), ensure_ascii=False, indent=1)
    print("\nwrote", OUT)


if __name__ == "__main__":
    main()
