"""Does closing load BIAS the measured perf_index, or only widen its spread?

`091850` showed the CV ceiling trip is a host-load property (closing
loadavg[0] < 8 => 0/32 trips; >= 10 => 19/21).  Two very different worlds follow:

  (i) load only widens the spread -> ABBA + median-of-4 cancels the mean shift,
      so contamination costs DRAWS (the CV ceiling throws them away) but does not
      corrupt `perf_index` itself; the archive's accepted rows stay trustworthy;
  (ii) load biases the ratio -> high-L1 draws are systematically inflated or
      deflated, the 1.03 bar reads differently on a busy box, and every accepted
      row taken at high L1 has to be revisited.

This script distinguishes them on the archive:

  * slope / spearman of perf_index against closing L1 (non-widen candidates);
  * the same per case (decode_b1 / decode_b8 / prefill_512 ratios);
  * the A/A runs, which have a known truth of 1.0 -- their pi at high vs low L1
    is the cleanest bias read;
  * the per-round structure: is there a monotone drift of the per-round ratio
    with round index inside a run (the load ramp arriving mid-window), and does
    its direction depend on L1?

Read-only.  Writes only its own JSON next to itself.
"""

import glob
import json
import os
import statistics as st

ROOT = "/data/home/lucasbai/code/mini-vllm"
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "load_bias.json")
CASES = ("decode_b1", "decode_b8", "prefill_512")
WIDEN_KEYS = ("widen", "runtime-threads", "thd-", "prefill-", "threads to", "24 threads", "32 thread")


def ledgers():
    out = {}
    for p in glob.glob(os.path.join(ROOT, "benchmarks/ledger/*.json")):
        try:
            x = json.load(open(p))
        except Exception:
            continue
        out[x.get("run_id") or os.path.basename(p)[:-5]] = x
    return out


def is_widen(rid, led):
    x = led.get(rid) or {}
    t = " ".join(str(x.get(k) or "") for k in ("reason", "proposal_id", "tl_signoff")).lower()
    return any(k in t for k in WIDEN_KEYS)


def is_aa(d):
    c = (d.get("candidate") or {}).get("sha")
    b = (d.get("baseline") or {}).get("sha")
    rid = str(d.get("run_id") or "")
    return (c is not None and c == b) or "aa" in rid


def ols(xs, ys):
    n = len(xs)
    if n < 3:
        return None
    mx, my = st.mean(xs), st.mean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    if sxx == 0:
        return None
    b = sxy / sxx
    a = my - b * mx
    resid = [y - (a + b * x) for x, y in zip(xs, ys)]
    s = (sum(r * r for r in resid) / max(1, n - 2)) ** 0.5
    se = s / sxx ** 0.5
    return {"slope_per_load_unit": b, "se": se, "t": b / se if se else None,
            "n": n, "intercept": a}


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


def main():
    led = ledgers()
    runs = []
    for p in sorted(glob.glob(os.path.join(ROOT, "benchmarks/results/gates/*/comparison.json"))):
        d = json.load(open(p))
        prov = d.get("provenance") or {}
        end = prov.get("env_end") or d.get("loadavg")
        if not end or len(end) < 3:
            continue
        m = d.get("metrics") or {}
        if not all(k in m for k in CASES):
            continue
        rid = d.get("run_id")
        ratios = {}
        for case in CASES:
            key = "ratio_ttft_base_over_candidate" if case == "prefill_512" else "ratio_tok_s"
            ratios[case] = m[case].get(key)
        rounds = [r for r in (d.get("rounds") or []) if r.get("perf_index") is not None]
        runs.append({
            "run_id": rid, "L1": float(end[0]), "L15": float(end[2]),
            "pi": d.get("perf_index"), "ratios": ratios,
            "widen": is_widen(rid, led), "aa": is_aa(d),
            "has_ledger": rid in led,
            "round_pis": [r["perf_index"] for r in rounds],
            "n_rounds": len(rounds),
        })

    out = {"n_runs": len(runs)}
    # Classification comes from cv_load_corrected.py, which matches gate dirs to
    # ledger rows by perf_index instead of run_id: 12 dirs carry datetime-style
    # ids with no ledger row of their own, and the run_id-based test silently
    # labelled them "plain" (contaminating both buckets).  See the correction
    # note in docs/PROPOSAL_HOST_ADMISSION.md 2.1.
    try:
        corr = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                          "cv_load_corrected.json")))
        cls = {r["run_id"]: r["cls"] for r in corr["runs"]}
    except Exception:
        cls = {}
    for r in runs:
        r["cls"] = cls.get(r["run_id"], "unknown")
    out["classification"] = {
        "source": "cv_load_corrected.json (perf_index-matched)",
        "counts": {c: sum(1 for r in runs if r["cls"] == c) for c in ("plain", "widen", "unknown")},
    }
    plain = [r for r in runs if r["cls"] == "plain" and not r["aa"]]
    aa = [r for r in runs if r["aa"]]
    widen = [r for r in runs if r["cls"] == "widen"]
    unled = [r for r in runs if r["cls"] == "unknown"]
    print(f"runs={len(runs)}  plain={len(plain)}  A/A={len(aa)}  widen={len(widen)}\n")

    print("== bias test: perf_index vs closing loadavg[0] (plain candidates) ==")
    xs = [r["L1"] for r in plain]
    ys = [r["pi"] for r in plain if r["pi"] is not None]
    xs2 = [r["L1"] for r in plain if r["pi"] is not None]
    fit = ols(xs2, ys)
    out["pi_vs_L1"] = {"ols": fit, "spearman": round(spearman(xs2, ys), 3)}
    print(f"  OLS slope = {fit['slope_per_load_unit']:+.5f} pi per load unit "
          f"(se {fit['se']:.5f}, t {fit['t']:+.2f}, n={fit['n']})")
    print(f"  spearman = {spearman(xs2, ys):+.3f}")
    for lo, hi in ((0, 8), (8, 10), (10, 12), (12, 99)):
        sel = [r["pi"] for r in plain if r["pi"] is not None and lo <= r["L1"] < hi]
        if sel:
            print(f"  L1[{lo},{hi}) n={len(sel):>2} median pi={st.median(sel):.4f} mean={st.mean(sel):.4f}")
            out.setdefault("pi_by_L1", {})[f"[{lo},{hi})"] = {
                "n": len(sel), "median": round(st.median(sel), 4), "mean": round(st.mean(sel), 4)}

    print("\n== per-case ratio vs L1 (plain) ==")
    out["case_ratio_vs_L1"] = {}
    for case in CASES:
        sel = [(r["L1"], r["ratios"][case]) for r in plain
               if r["ratios"][case] is not None and r["pi"] is not None]
        if len(sel) < 5:
            continue
        f = ols([a for a, _ in sel], [b for _, b in sel])
        rho = spearman([a for a, _ in sel], [b for _, b in sel])
        print(f"  {case:12s} slope={f['slope_per_load_unit']:+.5f} (t {f['t']:+.2f}, n={f['n']}) spearman={rho:+.3f}")
        out["case_ratio_vs_L1"][case] = {"ols": f, "spearman": round(rho, 3)}

    print("\n== A/A runs (truth = 1.0) ==")
    for r in aa:
        print(f"  {r['run_id']:18s} L1={r['L1']:5.1f} pi={r['pi']:.4f} rounds={[round(v,3) for v in r['round_pis']]}")
    out["aa"] = [{"run_id": r["run_id"], "L1": r["L1"], "pi": r["pi"], "rounds": r["round_pis"]} for r in aa]

    print("\n== within-run drift: corr(round index, per-round pi) ==")
    drift = []
    for r in plain:
        if r["n_rounds"] < 4:
            continue
        idx = list(range(r["n_rounds"]))
        rho = spearman(idx, r["round_pis"])
        drift.append((r["run_id"], r["L1"], rho, r["round_pis"]))
    if drift:
        rhos = [d[2] for d in drift]
        print(f"  n={len(rhos)} median rho={st.median(rhos):+.3f} mean={st.mean(rhos):+.3f}")
        hi = [d[2] for d in drift if d[1] >= 10]
        lo = [d[2] for d in drift if d[1] < 8]
        print(f"  L1>=10 n={len(hi)} median rho={st.median(hi):+.3f}" if hi else "  no high-L1")
        print(f"  L1<8   n={len(lo)} median rho={st.median(lo):+.3f}" if lo else "  no low-L1")
        out["drift"] = {"n": len(rhos), "median_rho": round(st.median(rhos), 3),
                        "median_rho_L1_ge_10": round(st.median(hi), 3) if hi else None,
                        "median_rho_L1_lt_8": round(st.median(lo), 3) if lo else None}
        out["drift_detail"] = [{"run_id": d[0], "L1": d[1], "rho": round(d[2], 3)} for d in drift]

    with open(OUT, "w") as f:
        json.dump(out, f, indent=1, ensure_ascii=False)
    print("\nwrote", OUT)


if __name__ == "__main__":
    main()
