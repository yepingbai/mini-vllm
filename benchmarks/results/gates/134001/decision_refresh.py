"""Refresh the (bar, m) decision frontier with the two facts the packet predates.

DECISION_PACKET_GATE.md was written at 115006-r2 from two quantities: sigma_b (draw-to-draw
SD) and sigma_w (round-to-round SD).  Two measurements since then change every cell of its
table and none of them touches a threshold:

  1. --max-cv is a HARD failure that fires on 7 of 15 same-code draws
     (docs/ANALYSIS_CV_FALSE_REJECT.md, rate = 0.4667), so a draw that would have cleared the
     bar is refused for spread.  CV only ever removes acceptances, so it multiplies power and
     leaves the false-accept rate alone.
  2. The n=15 A/A pool gives the per-draw SD directly (docs/ANALYSIS_NULL_RECALIBRATION.md,
     P_r4 sigma = 1.489%), and ANALYSIS_VARIANCE_BUDGET.md splits off a 0.64% session term
     that m draws inside ONE cycle cannot average away.

So:  SD_m = sqrt(session^2 + resid^2/m),  realized_power = cv_clear * P(z >= bar).
Arithmetic only; run_gate is not started and no file under benchmarks/golden or mini_vllm is
touched.
"""
import json
import math
import os

ROOT = os.path.abspath(__file__)
for _ in range(5):
    ROOT = os.path.dirname(ROOT)

CV_CLEAR = 1.0 - 7.0 / 15.0          # 0.5333, measured on 15 same-code draws
SESSION_SD = 0.0064                  # shared per cycle, ANALYSIS_VARIANCE_BUDGET.md
DRAW_SD = 0.01489                    # P_r4 sigma, n=13 draw pool
RESID_SD = math.sqrt(DRAW_SD ** 2 - SESSION_SD ** 2)

BARS = [1.030, 1.025, 1.020, 1.018, 1.015, 1.012, 1.010, 1.005]
DRAWS = [1, 2, 3, 4, 6]
EFFECTS = [0.01, 0.02, 0.03]
DRAW_SECONDS = 200.0


def phi(x):
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def sd_of(m):
    return math.sqrt(SESSION_SD ** 2 + RESID_SD ** 2 / m)


def p_at_least(bar, effect, m):
    return 1.0 - phi((bar - (1.0 + effect)) / sd_of(m))


def main():
    grid = {}
    for bar in BARS:
        for m in DRAWS:
            fa = p_at_least(bar, 0.0, m)
            raw = {f"{e:.2f}": p_at_least(bar, e, m) for e in EFFECTS}
            grid[f"{bar:.3f}/m{m}"] = {
                "false_accept": fa,
                "power_raw": raw,
                "power_realized": {k: v * CV_CLEAR for k, v in raw.items()},
                "cost_s": DRAW_SECONDS * m,
                "cv_breach_draws": CV_CLEAR,
            }
    # the packet's own recommendation, restated with the CV cap folded in
    rec = {"bar": 1.013, "m": 4, "false_accept": p_at_least(1.013, 0.0, 4),
           "power_2pct_raw": p_at_least(1.013, 0.02, 4),
           "power_2pct_realized": p_at_least(1.013, 0.02, 4) * CV_CLEAR,
           "power_3pct_realized": p_at_least(1.013, 0.03, 4) * CV_CLEAR,
           "cost_s": 800.0}
    # best cell that still holds false_accept <= 5%
    best = None
    for key, cell in grid.items():
        if cell["false_accept"] > 0.05:
            continue
        v = cell["power_realized"]["0.02"]
        if best is None or v > best["power_realized_2pct"]:
            best = {"cell": key, "power_realized_2pct": v,
                    "false_accept": cell["false_accept"], "cost_s": cell["cost_s"]}
    # can any cell reach 80% realized power at <= 5% false accept, at any bar down to 1.005?
    reachable = [k for k, c in grid.items()
                 if c["false_accept"] <= 0.05 and c["power_realized"]["0.02"] >= 0.80]
    out = {
        "cv_clear_rate": CV_CLEAR,
        "sd_by_draws": {m: sd_of(m) for m in DRAWS},
        "session_sd": SESSION_SD, "draw_sd": DRAW_SD, "resid_sd": RESID_SD,
        "grid": grid, "packet_recommendation_restated": rec,
        "best_cell_at_5pct_false_accept": best,
        "cells_reaching_80pct_realized_power": reachable,
        "note": "power is an upper bound: it models only the perf_index bar, not the "
                "case floors, rounds_not_consistent or the accuracy set",
    }
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "decision_refresh.json")
    json.dump(out, open(path, "w"), indent=1, sort_keys=True)
    print(f"cv_clear={CV_CLEAR:.4f} resid_sd={RESID_SD*100:.3f}%")
    print("m: " + "  ".join(f"{m}={sd_of(m)*100:.3f}%" for m in DRAWS))
    for m in DRAWS:
        row = grid[f"1.030/m{m}"]
        print(f"1.030 m={m}: fa={row['false_accept']*100:.1f}% "
              f"p(+2%)raw={row['power_raw']['0.02']*100:.0f}% "
              f"realized={row['power_realized']['0.02']*100:.1f}%")
    print("packet rec 1.013/m4:", {k: (round(v, 4) if isinstance(v, float) else v)
                                   for k, v in rec.items()})
    print("best@5%:", best)
    print("cells hitting 80% realized:", reachable)
    print("wrote", path)


main()
