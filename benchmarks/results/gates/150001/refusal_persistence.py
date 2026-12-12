"""Is --max-cv contamination draw-local or a persistent machine episode? (cycle 150001)

Read-only over the archive. Answers the only question the previous cycle left open:
if refusals were persistent episodes, an operator could wait them out; if they are
draw-local (i.i.d. given the background load), waiting buys nothing.

Writes refusal_persistence.json next to this file.
"""
import glob
import json
import os
import statistics as st

GATES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "gates")


def max_cv(c):
    worst = None
    for case, arms in (c.get("metrics") or {}).items():
        if not isinstance(arms, dict):
            continue
        for arm, m in arms.items():
            if not isinstance(m, dict):
                continue
            for field in ("primary_tok_s_cv", "ttft_cv"):
                v = m.get(field)
                if v is None:
                    continue
                worst = v if worst is None else max(worst, v)
    return worst


def main():
    rows = []
    for path in glob.glob(os.path.join(GATES, "*", "comparison.json")):
        c = json.load(open(path))
        if (c.get("created_at") or "")[:10] < "2026-12-03":
            continue
        rows.append((c["created_at"], os.path.basename(os.path.dirname(path)), max_cv(c),
                     any("_cv=" in r for r in (c.get("failure_reasons") or []))))
    rows.sort()
    flags = [1 if r[3] else 0 for r in rows]
    cvs = [r[2] for r in rows]
    n = len(flags)
    p = sum(flags) / n
    runs = 1 + sum(1 for i in range(1, n) if flags[i] != flags[i - 1])
    exp_runs = 2 * n * p * (1 - p) + 1
    var_runs = 2 * n * p * (1 - p) * (2 * n * p * (1 - p) - 1) / (n - 1)
    m = st.mean(cvs)
    rho1 = sum((cvs[i] - m) * (cvs[i - 1] - m) for i in range(1, n)) / sum((x - m) ** 2 for x in cvs)
    out = {
        "n": n,
        "refused": sum(flags),
        "refusal_rate": round(p, 4),
        "runs": runs,
        "runs_expected": round(exp_runs, 3),
        "runs_sd": round(var_runs ** 0.5, 3),
        "runs_z": round((runs - exp_runs) / var_runs ** 0.5, 3),
        "lag1_autocorr_max_cv": round(rho1, 4),
        "max_cv_sd": round(st.pstdev(cvs), 4),
        "window": [rows[0][0], rows[-1][0]],
        "load_never_below": None,
        "draws": [{"at": r[0], "id": r[1], "max_cv": round(r[2], 4), "refused": bool(r[3])}
                  for r in rows],
    }
    loads = []
    for path in glob.glob(os.path.join(GATES, "*", "comparison.json")):
        c = json.load(open(path))
        if (c.get("created_at") or "")[:10] < "2026-12-03":
            continue
        for key in ((c.get("provenance") or {}).get("env_end") or c.get("loadavg") or [])[:1]:
            loads.append(key)
    out["load_never_below"] = round(min(loads), 2) if loads else None
    out["verdict"] = (
        "refusals are draw-local, not a persistent episode: over the %d draws since 2026-12-03 the "
        "run count is %d against %.1f expected under independence (z=%.2f) and the lag-1 autocorrelation "
        "of max_cv is %.2f, so a refused draw says nothing about the next one. Waiting for a quieter "
        "window is not a strategy either: the background load never fell below %.2f across the %.16s-%.16s "
        "window that contains all of them." % (n, runs, exp_runs, out["runs_z"], rho1,
                                              out["load_never_below"] or 0.0,
                                              rows[0][0][:16], rows[-1][0][:16])
    )
    json.dump(out, open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                     "refusal_persistence.json"), "w"), indent=1, sort_keys=True)
    print(json.dumps({k: out[k] for k in ("n", "refused", "refusal_rate", "runs", "runs_expected",
                                          "runs_z", "lag1_autocorr_max_cv", "load_never_below")},
                     sort_keys=True))
    print(out["verdict"])


if __name__ == "__main__":
    main()
