"""Would the shortlisted gate options behave as advertised on the *measured* null?

``docs/DECISION_PACKET_GATE.md`` scores options A (bar 1.030, 1 draw), B (1.013,
4 draws) and C (1.015, 3 draws) with a Gaussian centred exactly at 1.0.  The
whole point of that centring is that the 11 same-code (A/A) draws have a mean of
1.0081, which is +0.43 sigma -- not significant (t = 0.89), but also not zero,
and the false-accept rate is exquisitely sensitive to it because every candidate
bar sits only ~1 sigma above 1.0.

This script therefore reports both readings for the whole bar x draws frontier:

  analytic   -- Gaussian(1.0, pool_sd/sqrt(m)), the packet's convention;
  empirical  -- bootstrap the m-draw mean from the actually recorded A/A draws,
                which keeps whatever level and shape the box really produced.

and then replays two concrete zero-effect runs (111224 = 1.0316, 114004 = 0.9921)
and every accepted version through each option, so the vote can be argued with
real readings rather than a model.

Run: python option_replay.py
"""

import json
import math
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = HERE
for _ in range(4):
    ROOT = os.path.dirname(ROOT)

CALIB = os.path.join(ROOT, "benchmarks", "results", "gates", "112156", "null_recalibration.json")
LEDGER = os.path.join(ROOT, "benchmarks", "ledger")
REPS = 200_000
SEED = 20261204

BARS = [1.030, 1.025, 1.020, 1.018, 1.015, 1.013, 1.012, 1.010]
DRAWS = [1, 2, 3, 4, 6]
SHORTLIST = {"A": (1.030, 1), "B": (1.013, 4), "C": (1.015, 3)}
NO_EFFECT = {"111224": 1.0316442212805603, "114004": 0.9921245}


def sf(z: float) -> float:
    """Standard normal survival function."""
    return 0.5 * math.erfc(z / math.sqrt(2.0))


def main() -> dict:
    calib = json.load(open(CALIB))
    draws = calib["draws"]
    by_label = {d["label"]: d["perf_index"] for d in draws}
    pools = {
        name: np.array([by_label[x] for x in calib["pools"][name]["draws"]], dtype=float)
        for name in ("P_all", "P_clean", "P_r4", "P_r4_clean")
    }

    # The per-cell CV rule is a hard failure independent of perf_index, and on
    # same-code draws it fires at a measurable rate.  A candidate has to clear it
    # too, so every option's power is multiplied by the CV-clear rate.
    cv_rate = (calib.get("cv_breach") or {}).get("rate")

    rng = np.random.default_rng(SEED)
    grid = []
    for name, pool in pools.items():
        sd = float(pool.std(ddof=1))
        for bar in BARS:
            for m in DRAWS:
                se = sd / np.sqrt(m)
                idx = rng.integers(0, pool.size, size=(REPS, m))
                means = pool[idx].mean(axis=1)
                cell = {
                    "pool": name,
                    "bar": bar,
                    "draws": m,
                    "pool_mean": float(pool.mean()),
                    "pool_sd": sd,
                    "se_of_mean": se,
                    "analytic_false_accept": sf((bar - 1.0) / se),
                    "empirical_false_accept": float((means >= bar).mean()),
                    "analytic_power": {
                        "+1%": float(sf((bar - 1.01) / se)),
                        "+2%": float(sf((bar - 1.02) / se)),
                        "+3.5%": float(sf((bar - 1.035) / se)),
                    },
                    "cost_s": 200.0 * m,
                    "cv_clear_rate": (1.0 - cv_rate) if cv_rate is not None else None,
                    "realized_power": {
                        k: v * (1.0 - cv_rate) if cv_rate is not None else None
                        for k, v in (
                            ("+1%", float(sf((bar - 1.01) / se))),
                            ("+2%", float(sf((bar - 1.02) / se))),
                            ("+3.5%", float(sf((bar - 1.035) / se))),
                            ("+5%", float(sf((bar - 1.05) / se))),
                        )
                    },
                }
                grid.append(cell)

    # Replay: probability that each option would pass a candidate whose recorded
    # reading is taken at face value as the true effect.
    accepted = []
    for fn in sorted(os.listdir(LEDGER)):
        if not fn.endswith(".json"):
            continue
        row = json.load(open(os.path.join(LEDGER, fn)))
        if str(row.get("decision", "")).lower() in ("accepted", "merged", "landed"):
            accepted.append({"run_id": row.get("run_id"), "perf_index": float(row.get("perf_index") or 0.0)})

    sd_all = float(pools["P_r4"].std(ddof=1))
    replay = {}
    for option, (bar, m) in SHORTLIST.items():
        se = sd_all / np.sqrt(m)
        entries = []
        for rid, pi in NO_EFFECT.items():
            entries.append({"run_id": rid, "kind": "zero-effect (A/A)", "perf_index": pi, "p_pass": sf((bar - pi) / se)})
        for row in accepted:
            entries.append(
                {"run_id": row["run_id"], "kind": "accepted", "perf_index": row["perf_index"], "p_pass": sf((bar - row["perf_index"]) / se)}
            )
        replay[option] = {"bar": bar, "draws": m, "entries": entries}

    # The headline comparison for the three shortlisted options.
    headline = {}
    for option, (bar, m) in SHORTLIST.items():
        row = {}
        for name, pool in pools.items():
            cell = next(c for c in grid if c["pool"] == name and c["bar"] == bar and c["draws"] == m)
            row[name] = {
                "analytic_false_accept": cell["analytic_false_accept"],
                "empirical_false_accept": cell["empirical_false_accept"],
                "analytic_power_+2%": cell["analytic_power"]["+2%"],
            }
        headline[option] = row

    return {
        "schema": 1,
        "note": (
            "Analytic = Gaussian centred at 1.0 with the pool's own SD over sqrt(m). Empirical = bootstrap of the "
            "m-draw mean from the recorded A/A draws, so it keeps the measured level (+0.43 sigma, t = 0.89, not "
            "significant). The truth is bracketed by the two columns; the packet quotes only the left one."
        ),
        "reps": REPS,
        "seed": SEED,
        "cv_breach_rate": cv_rate,
        "pool_stats": {k: {"n": int(v.size), "mean": float(v.mean()), "sd": float(v.std(ddof=1))} for k, v in pools.items()},
        "shortlist": {k: {"bar": v[0], "draws": v[1]} for k, v in SHORTLIST.items()},
        "headline": headline,
        "grid": grid,
        "zero_effect_readings": NO_EFFECT,
        "replay": replay,
        "reading": (
            "The empirical false-accept column is the one that matters for a vote: on the only null distribution this "
            "box has actually produced, bar 1.030/1 draw had 1 of 11 recorded draws at or above it, and every option that "
            "moves the bar to ~1.013-1.015 multiplies the zero-effect pass rate rather than dividing it, because the "
            "measured level sits at +0.8% and the bar would sit only ~0.5% above that."
        ),
    }


if __name__ == "__main__":
    res = main()
    with open(os.path.join(HERE, "option_replay.json"), "w") as fh:
        json.dump(res, fh, indent=2, sort_keys=True)
    print("pool stats:", json.dumps(res["pool_stats"]))
    for option, row in res["headline"].items():
        for pool in ("P_all", "P_clean", "P_r4", "P_r4_clean"):
            r = row[pool]
            print(
                f"{option} bar={res['shortlist'][option]['bar']} m={res['shortlist'][option]['draws']} [{pool}] "
                f"FA analytic {r['analytic_false_accept']:.1%} vs empirical {r['empirical_false_accept']:.1%} "
                f"| power +2% {r['analytic_power_+2%']:.0%}"
            )
