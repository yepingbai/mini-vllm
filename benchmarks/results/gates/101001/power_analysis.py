"""Power of the gate as it is actually built.

Estimates the round-to-round scatter of perf_index from the archived ledger
(rounds[].perf_index, all rows have 4 rounds), then answers: with a 4-round mean,
what is the probability of clearing a given bar as a function of the candidate's TRUE
effect? And how many rounds would be needed for 90% power to separate 1.00 from 1.03?

Read-only. Normal approximation, one-sided test at the bar (the gate compares a point
estimate to a threshold, it does not run a test), z_{0.90}=1.2816, z_{0.95}=1.6449.
"""
import glob
import json
import math
import os
import statistics

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "power_analysis.json")
Z90 = 1.2816
Z95 = 1.6449


def norm_sf(x):
    """P(Z > x)."""
    return 0.5 * math.erfc(x / math.sqrt(2))


def load():
    rows = []
    for p in sorted(glob.glob("benchmarks/ledger/*.json")):
        try:
            d = json.load(open(p))
        except Exception:
            continue
        if isinstance(d, dict) and d.get("kind") == "gate_comparison":
            rows.append(d)
    return rows


def main():
    rows = load()
    round_sds, null_pis = [], []
    for d in rows:
        v = [r.get("perf_index") for r in (d.get("rounds") or []) if r.get("perf_index")]
        if len(v) == 4:
            round_sds.append({"run_id": d["run_id"], "sd": statistics.stdev(v), "pi": d.get("perf_index")})
        txt = (str(d.get("proposal_id")) + str(d.get("notes"))).lower()
        if "null" in txt or "-rel" in txt or d.get("proposal_id", "").startswith(("rel-", "corr-")):
            null_pis.append((d["run_id"], d.get("perf_index")))

    sd_round = statistics.mean(r["sd"] for r in round_sds)
    sd_round_median = statistics.median(r["sd"] for r in round_sds)
    # between-run scale of a whole 4-round pi, from rows whose candidate should not help
    null_vals = [p for _, p in null_pis if p]
    sd_between = statistics.stdev(null_vals) if len(null_vals) > 1 else None

    def se(n, sd=sd_round):
        return sd / math.sqrt(n)

    def p_pass(true, bar, n, sd=sd_round):
        return norm_sf((bar - true) / se(n, sd))

    designs = {
        "current_4rounds_bar1.03": (4, 1.03),
        "E_8rounds_bar1.02": (8, 1.02),
        "H_16rounds_bar1.02": (16, 1.02),
        "hypothetical_8rounds_bar1.03": (8, 1.03),
    }
    effects = [1.00, 1.01, 1.02, 1.025, 1.03, 1.04, 1.05]
    table = {name: {("%.3f" % t): round(p_pass(t, bar, n), 4) for t in effects} for name, (n, bar) in designs.items()}

    req = {}
    for delta in (0.03, 0.025, 0.02, 0.01):
        n = ((Z90 + Z95) * sd_round / delta) ** 2
        req["%.3f" % delta] = {"rounds_mean_estimator": math.ceil(n), "rounds_median_estimator": math.ceil(n * 1.56)}
    mde4 = (Z90 + Z95) * se(4)

    summary = {
        "rows_with_4_rounds": len(round_sds),
        "sd_round_pi_mean": round(sd_round, 4),
        "sd_round_pi_median": round(sd_round_median, 4),
        "sd_round_pi_p25_p75": [
            round(sorted(r["sd"] for r in round_sds)[len(round_sds) // 4], 4),
            round(sorted(r["sd"] for r in round_sds)[3 * len(round_sds) // 4], 4),
        ],
        "se_of_4round_mean": round(se(4), 4),
        "mde_at_90pct_power_4rounds": round(mde4, 4),
        "null_rows": [r for r in null_pis if r[1]],
        "sd_between_null_rows": round(sd_between, 4) if sd_between else None,
        "pass_probability_by_true_effect": table,
        "rounds_needed_for_90pct_power": req,
        "note": "mean-of-rounds used as the estimator; the gate actually compares one perf_index built from 4 rounds, so treat n as rounds of the same design. Median-of-4 has ~1.25x the SD of the mean (1.56x the rounds for equal power).",
    }
    json.dump({"summary": summary, "round_scatter": round_sds}, open(OUT, "w"), indent=2, sort_keys=True)
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
