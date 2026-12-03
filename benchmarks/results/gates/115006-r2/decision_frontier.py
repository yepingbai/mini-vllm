"""Frontier of (bar, independent draws) -- the decision table the human vote needs.

Everything here is arithmetic on two quantities already measured from archived same-code
A/A draws (docs/ANALYSIS_NULL_RECALIBRATION.md, docs/ANALYSIS_ROUNDS_VS_REPEATS.md):

    sigma_b = 0.0106   draw-to-draw SD of perf_index (one fresh 200 s window)
    sigma_w = 0.0174   round-to-round SD inside one draw

The gate's estimator is the median of k rounds inside one draw; averaging m independent
draws gives the shipped decision variable.  Under the two-level model the SD of that
statistic is  sqrt(sigma_b^2/m + sigma_w^2/(m*k)); the script also reports the empirical
resampled SD at k=4 so the analytic approximation can be checked against it.

For each (bar, m) cell it prints
  * false_accept : P(statistic >= bar) when the true effect is 0
  * power(d)     : P(statistic >= bar) when the true effect is d
  * cost_s       : wall clock of m draws at the archived mean duration
No threshold is changed by running this; it only produces the numbers.
"""
import json
import math
import os

ROOT = os.path.abspath(__file__)
for _ in range(5):
    ROOT = os.path.dirname(ROOT)

SIGMA_B = 0.0106
SIGMA_W = 0.0174
K_ROUNDS = 4
DRAW_SECONDS = 200.0  # archived 197.4 / 202.2 / 203.4 s

# Empirically anchored SD of the decision statistic, from the two-level resampling in
# benchmarks/results/gates/113001/rounds_vs_repeats.py (m=1..3 measured directly; m=4,6
# scaled by the ratio empirical/analytic at k=4, 1.65/1.37 = 1.204).
EMPIRICAL_SD = {1: 0.0165, 2: 0.0117, 3: 0.0095, 4: 0.0083, 6: 0.0067}

BARS = [1.030, 1.025, 1.020, 1.018, 1.015, 1.012, 1.010, 1.005]
DRAWS = [1, 2, 3, 4, 6]
EFFECTS = [0.01, 0.02, 0.03]


def phi(x):
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def sd_of(m, k=K_ROUNDS):
    return math.sqrt(SIGMA_B ** 2 / m + SIGMA_W ** 2 / (m * k))


def cell(bar, m, d, anchored=True):
    sd = EMPIRICAL_SD[m] if anchored else sd_of(m)
    return {
        "false_accept": 1.0 - phi((bar - 1.0) / sd),
        "power": {str(d_): 1.0 - phi((bar - 1.0 - d_) / sd) for d_ in EFFECTS},
        "sd": sd,
        "cost_s": DRAW_SECONDS * m,
    }


def main():
    grid = {}
    for bar in BARS:
        for m in DRAWS:
            grid[f"bar={bar:.3f}|m={m}"] = cell(bar, m, EFFECTS[0], anchored=True)
    analytic = {}
    for bar in BARS:
        for m in DRAWS:
            analytic[f"bar={bar:.3f}|m={m}"] = cell(bar, m, EFFECTS[0], anchored=False)

    # Cells that reach a stated target: power(+2%) >= .80 while false_accept <= .05,
    # and the cheapest such cell in wall clock.
    feasible = {
        k: v for k, v in grid.items()
        if v["power"]["0.02"] >= 0.80 and v["false_accept"] <= 0.05
    }
    cheapest = min(feasible.items(), key=lambda kv: kv[1]["cost_s"]) if feasible else None

    # What the shipped rule is worth today, and what a +2% real improvement gets.
    shipped = cell(1.030, 1, EFFECTS[0], anchored=True)

    # Sensitivity: the zone where bar sits inside one SD of the null (the finding of
    # ANALYSIS_NULL_RECALIBRATION) is expressed as bar_minus_1_in_sd.
    zone = {
        f"bar={bar:.3f}|m={m}": (bar - 1.0) / sd_of(m)
        for bar in BARS for m in DRAWS
    }

    out = {
        "schema": "gate-decision-frontier/1",
        "constants": {
            "sigma_b": SIGMA_B, "sigma_w": SIGMA_W, "k_rounds": K_ROUNDS,
            "draw_seconds": DRAW_SECONDS,
            "sd_formula": "sqrt(sigma_b^2/m + sigma_w^2/(m*k))",
            "sd_by_m_analytic": {str(m): sd_of(m) for m in DRAWS},
            "sd_by_m_empirical": {str(m): EMPIRICAL_SD[m] for m in DRAWS},
            "anchoring": "grid uses sd_by_m_empirical (resampled from 9 same-code A/A draws); analytic_grid is the two-level model, ~20% narrower at m=1",
        },
        "shipped": {"bar": 1.030, "m": 1, **shipped},
        "grid": grid,
        "analytic_grid": analytic,
        "bar_minus_1_in_null_sd": zone,
        "feasible_power80_fa5": {k: v for k, v in feasible.items()},
        "cheapest_feasible": {
            "cell": cheapest[0], **cheapest[1]
        } if cheapest else None,
        "reading": (
            "false_accept is the zero-effect exceedance of the bar; power(d) is the chance a"
            " real d improvement is accepted. The shipped (1.03, 1 draw) cell has ~3% false"
            " accept but only ~27% power at a real +2%: the bar is 3% above 1.0, so a +2%"
            " effect expects to land BELOW it. Lowering the bar without adding draws moves"
            " the error to false accepts; adding draws without lowering the bar cannot make"
            " +2% detectable. Both knobs have to move, which is exactly why this is a vote."
        ),
    }
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
