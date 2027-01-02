"""Does a host-load admission rule have anything to gate on?

PROPOSAL_HOST_ADMISSION.md wants to refuse/annotate draws by host load.  ANALYSIS_LOAD_PROVENANCE
retracted the quiet/busy framing because provenance.env_start (loadavg before the gate starts)
lands in 0.6-1.7 on every recording draw.  This script asks the operational version of the
question instead: inside that observed range, does 1-min load at gate start predict either the
measured perf_index or a --max-cv refusal?  If it does not, an admission rule has no signal to
act on, and the proposal's premise is empty at the loads actually recorded.

Read-only: reads archived comparison.json, runs no benchmark.
"""
from __future__ import annotations
import json, math, os, statistics as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
GATES = os.path.join(ROOT, "benchmarks", "results", "gates")
IDS = ["110003", "111224", "113627", "122003", "200739", "231304", "114004",
       "122008", "123009", "125002", "130001", "131004", "132013", "133009", "135001-r2"]


def rank(vals):
    order = sorted(range(len(vals)), key=lambda i: vals[i])
    r = [0.0] * len(vals)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and vals[order[j + 1]] == vals[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            r[order[k]] = avg
        i = j + 1
    return r


def spearman(x, y):
    rx, ry = rank(x), rank(y)
    mx, my = st.mean(rx), st.mean(ry)
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    den = math.sqrt(sum((a - mx) ** 2 for a in rx) * sum((b - my) ** 2 for b in ry))
    return num / den if den else float("nan")


def max_cv(c):
    """same statistic decide() refuses on: largest per-case/per-arm CV among the decision fields."""
    worst = None
    for case, arms in (c.get("metrics") or {}).items():
        for arm, m in arms.items():
            if not isinstance(m, dict):
                continue
            for field in ("primary_tok_s_cv", "ttft_cv"):
                v = m.get(field)
                if v is None:
                    continue
                if case == "prefill_512" and field == "ttft_cv":
                    pass
                worst = v if worst is None else max(worst, v)
    return worst


def all_draws():
    """every archived draw that recorded a load at gate start, for the CV association."""
    out = []
    for path in sorted(__import__("glob").glob(os.path.join(GATES, "*", "comparison.json"))):
        try:
            c = json.load(open(path))
        except Exception:
            continue
        env = (c.get("provenance") or {}).get("env_start") or []
        if not env:
            continue
        reasons = c.get("failure_reasons") or []
        end = (c.get("provenance") or {}).get("env_end") or c.get("loadavg") or []
        out.append({"id": os.path.basename(os.path.dirname(path)),
                    "env_start_1m": env[0],
                    "env_end_1m": end[0] if end else None,
                    "max_cv": max_cv(c),
                    "pi": c.get("perf_index"),
                    "cv_refused": any("_cv=" in r for r in reasons)})
    return out


def main():
    rows = []
    for rid in IDS:
        path = os.path.join(GATES, rid, "comparison.json")
        if not os.path.exists(path):
            continue
        c = json.load(open(path))
        env = (c.get("provenance") or {}).get("env_start") or []
        reasons = c.get("failure_reasons") or []
        rows.append({"id": rid, "env_start_1m": env[0] if env else None,
                     "pi": c.get("perf_index"),
                     "cv_refused": any("_cv=" in r for r in reasons)})
    rows = [r for r in rows if r["env_start_1m"] is not None and r["pi"] is not None]
    xs = [r["env_start_1m"] for r in rows]
    pis = [r["pi"] for r in rows]
    cvs = [1.0 if r["cv_refused"] else 0.0 for r in rows]
    out = {
        "n": len(rows),
        "load_range": [min(xs), max(xs)],
        "load_options": sorted({round(v, 2) for v in xs}),
        "spearman_pi_vs_load": round(spearman(xs, pis), 4),
        "spearman_cv_vs_load": round(spearman(xs, cvs), 4),
        "mean_pi_below_median_load": None,
        "mean_pi_above_median_load": None,
        "rows": rows,
    }
    med = st.median(xs)
    lo = [r["pi"] for r in rows if r["env_start_1m"] <= med]
    hi = [r["pi"] for r in rows if r["env_start_1m"] > med]
    out["mean_pi_below_median_load"] = round(st.mean(lo), 5) if lo else None
    out["mean_pi_above_median_load"] = round(st.mean(hi), 5) if hi else None
    out["median_load"] = med
    # a sign test on the CV refusal split: does the more loaded half refuse more often?
    out["cv_refused_below_median_load"] = sum(1 for r in rows if r["env_start_1m"] <= med and r["cv_refused"])
    out["cv_refused_above_median_load"] = sum(1 for r in rows if r["env_start_1m"] > med and r["cv_refused"])
    out["verdict"] = (
        "load at gate start spans %.2f-%.2f; Spearman(pi, load) = %.3f, Spearman(CV refusal, load) = %.3f"
        % (out["load_range"][0], out["load_range"][1], out["spearman_pi_vs_load"], out["spearman_cv_vs_load"]))
    pooled = all_draws()
    px = [r["env_start_1m"] for r in pooled]
    pcv = [1.0 if r["cv_refused"] else 0.0 for r in pooled]
    out["pooled"] = {
        "n": len(pooled),
        "load_range": [min(px), max(px)] if px else None,
        "spearman_cv_vs_load": round(spearman(px, pcv), 4) if len(px) > 2 else None,
        "cv_refusal_rate": round(sum(pcv) / len(pcv), 4) if pcv else None,
        "median_load": st.median(px) if px else None,
        "cv_refused_below_median": sum(1 for r in pooled if px and r["env_start_1m"] <= st.median(px) and r["cv_refused"]),
        "cv_refused_above_median": sum(1 for r in pooled if px and r["env_start_1m"] > st.median(px) and r["cv_refused"]),
        "n_below_median": sum(1 for r in pooled if r["env_start_1m"] <= st.median(px)) if px else 0,
        "n_above_median": sum(1 for r in pooled if r["env_start_1m"] > st.median(px)) if px else 0,
    }
    ends = [(r["env_end_1m"], r["max_cv"], r["cv_refused"]) for r in pooled
            if r.get("env_end_1m") is not None and r.get("max_cv") is not None]
    out["end_load"] = {
        "n": len(ends),
        "load_range": [min(e[0] for e in ends), max(e[0] for e in ends)] if ends else None,
        "spearman_cvrefusal_vs_end": round(spearman([e[0] for e in ends],
                                                   [1.0 if e[2] else 0.0 for e in ends]), 4) if len(ends) > 2 else None,
        "spearman_maxcv_vs_end": round(spearman([e[0] for e in ends], [e[1] for e in ends]), 4) if len(ends) > 2 else None,
        "spearman_maxcv_vs_start": round(spearman(
            [r["env_start_1m"] for r in pooled if r.get("max_cv") is not None],
            [r["max_cv"] for r in pooled if r.get("max_cv") is not None]), 4),
        "rows": [{"id": r["id"], "start": round(r["env_start_1m"], 2),
                  "end": round(r["env_end_1m"], 2) if r.get("env_end_1m") is not None else None,
                  "max_cv": round(r["max_cv"], 4) if r.get("max_cv") is not None else None}
                 for r in pooled],
    }
    json.dump(out, open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                     "admission_signal.json"), "w"), indent=1, sort_keys=True)
    print(out["verdict"])
    print("mean pi below/above median load:", out["mean_pi_below_median_load"],
          out["mean_pi_above_median_load"])
    print("CV refusals below/above median load:", out["cv_refused_below_median_load"],
          "/", out["cv_refused_above_median_load"])
    print("pooled:", json.dumps(out["pooled"], sort_keys=True))
    print("end_load:", json.dumps(out["end_load"], sort_keys=True))
    for r in rows:
        print(f"  {r['id']:>10} load1m={r['env_start_1m']:.2f} pi={r['pi']:.4f} cv={r['cv_refused']}")


main()
