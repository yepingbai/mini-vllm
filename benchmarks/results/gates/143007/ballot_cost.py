"""Cost the four gate configurations the human vote can pick, in cycles.

Every previous analysis priced the gate in (false accept, power, wall clock).  The operator's
question is different: "with a candidate that is really +3%, how many cycles until it lands,
and how often does the gate admit a same-code draw?"  This script converts the measured
quantities into those two units, using only numbers already measured:

  * sigma(pi) under the null, median cell centre, n=11 draws ... 1.405% (142005)
  * CV clear rate, all fields ........ 0.4545 (6/11 refused, 140010)
  * CV clear rate, decision fields ... 0.8182 (2/11 refused, 140010)
  * one draw = 200 s

Read-only arithmetic: no benchmark is run, no threshold is changed.
"""
from __future__ import annotations
import json, math, os

SIGMA = 0.01405
CLEAR_ALL = 0.4545
CLEAR_DECISION = 0.8182
DRAW_SECONDS = 200.0

def p_at_least(bar, effect, sigma=SIGMA):
    return 0.5 * (1.0 - math.erf(((bar - 1.0 - effect) / sigma) / math.sqrt(2.0)))

OPTIONS = [
    {"id": "A", "name": "status quo: bar 1.030, CV on all fields", "bar": 1.030, "clear": CLEAR_ALL},
    {"id": "B", "name": "bar 1.020, CV on all fields", "bar": 1.020, "clear": CLEAR_ALL},
    {"id": "C", "name": "bar 1.015, CV on all fields", "bar": 1.015, "clear": CLEAR_ALL},
    {"id": "D", "name": "bar 1.030, CV only on decision fields", "bar": 1.030, "clear": CLEAR_DECISION},
    {"id": "E", "name": "bar 1.020, CV only on decision fields", "bar": 1.020, "clear": CLEAR_DECISION},
]

def main():
    rows = []
    for o in OPTIONS:
        p3 = p_at_least(o["bar"], 0.03)
        p2 = p_at_least(o["bar"], 0.02)
        p0 = p_at_least(o["bar"], 0.0)
        land3 = o["clear"] * p3
        land2 = o["clear"] * p2
        rows.append({
            "id": o["id"], "name": o["name"], "bar": o["bar"], "cv_clear": o["clear"],
            "p_pass_true_3pct": round(p3, 4), "p_pass_true_2pct": round(p2, 4),
            "land_rate_true_3pct": round(land3, 4),
            "cycles_per_landing_3pct": round(1.0 / land3, 2) if land3 else None,
            "cycle_cost_minutes_for_3pct": round(1.0 / land3 * DRAW_SECONDS / 60.0, 1) if land3 else None,
            "land_rate_true_2pct": round(land2, 4),
            "cycles_per_landing_2pct": round(1.0 / land2, 2) if land2 else None,
            "false_accepts_per_100_draws": round(100.0 * o["clear"] * p0, 2),
        })
    out = {"sigma_pi_pct": SIGMA * 100, "draw_seconds": DRAW_SECONDS,
           "cv_clear_all_fields": CLEAR_ALL, "cv_clear_decision_fields": CLEAR_DECISION,
           "known_false_accept_under_D": {"draw": "111224", "pi": 1.0316,
                                          "note": "recorded A/A draw whose only refusal reason is decode_b1 baseline ttft_cv; accepted at bar 1.030 under rule D (141004)"},
           "options": rows,
           "caveat": "single draw (m=1); combining independent draws needs the rule PROPOSAL_GATE_CALIBRATION describes and is not costed here"}
    json.dump(out, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "ballot_cost.json"), "w"),
              indent=1, sort_keys=True)
    print(f"{'id':<2} {'bar':<6} {'clear':<6} {'P(+3%)':<7} {'land3':<7} {'cycles':<7} {'min':<6} {'FA/100'}")
    for r in rows:
        print(f"{r['id']:<2} {r['bar']:<6.3f} {r['cv_clear']:<6.3f} {r['p_pass_true_3pct']:<7.3f} "
              f"{r['land_rate_true_3pct']:<7.3f} {r['cycles_per_landing_3pct']:<7.2f} "
              f"{r['cycle_cost_minutes_for_3pct']:<6.1f} {r['false_accepts_per_100_draws']}")
    print("P(+2%) by option:", {r["id"]: r["p_pass_true_2pct"] for r in rows})

main()
