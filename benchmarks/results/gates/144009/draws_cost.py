"""Fill in the missing column of the ballot: what do m independent draws actually buy?

docs/BALLOT_GATE.md priced single-draw options.  DECISION_PACKET_GATE.md says more independent
draws are the only way to buy power, but it multiplied the CV accept rate once, which is wrong
once --max-cv is a hard failure: a CV-refused draw is a wasted 200 s, not a draw you keep.  So
the operator's cost is

    expected draws  = m / c            (c = measured CV clear rate)
    expected time   = 200 s * m / (c * p_m)
    p_m             = P(mean of m draws >= bar) = 1 - Phi((bar-1-d)/(sigma/sqrt(m)))

with sigma = 1.405% (11 A/A draws, median centre, 142005) and c = 0.4545 / 0.8182 (140010).
The second equality is the point: p_m only rises when the true effect is ABOVE the bar, so for
an effect that sits exactly on the bar more draws buy nothing but confidence.

Read-only arithmetic: no benchmark, no threshold change.
"""
from __future__ import annotations
import json, math, os

SIGMA = 0.01405
CLEAR = {"all_fields": 0.4545, "decision_fields": 0.8182}
DRAW_S = 200.0


def p_m(bar, effect, m):
    return 0.5 * (1.0 - math.erf((((bar - 1.0 - effect)) / (SIGMA / math.sqrt(m)) / math.sqrt(2.0))))


def main():
    rows = []
    for rule, c in CLEAR.items():
        for bar in (1.030, 1.020):
            for d in (0.02, 0.03):
                for m in (1, 2, 3, 4):
                    p = p_m(bar, d, m)
                    draws = m / (c * p)
                    rows.append({
                        "cv_rule": rule, "bar": bar, "effect": d, "m": m,
                        "p_pass": round(p, 4),
                        "expected_draws": round(draws, 2),
                        "expected_minutes": round(draws * DRAW_S / 60.0, 1),
                    })
    json.dump({"sigma_pct": SIGMA * 100, "clear_rates": CLEAR, "rows": rows,
               "note": "expected_draws counts CV-refused draws as spent; p_pass is the probability the pooled "
                       "statistic of m draws clears the bar, conditional on all m draws having cleared CV"},
              open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "draws_cost.json"), "w"),
              indent=1, sort_keys=True)
    print(f"{'rule':<16}{'bar':<6}{'eff':<5}{'m':<3}{'p':<7}{'draws':<7}{'min'}")
    for r in rows:
        print(f"{r['cv_rule']:<16}{r['bar']:<6.3f}{r['effect']:<5.2f}{r['m']:<3}"
              f"{r['p_pass']:<7.3f}{r['expected_draws']:<7.2f}{r['expected_minutes']}")
    # the headline: at bar 1.020 a true +2% candidate sits exactly on the bar
    for m in (1, 2, 3, 4):
        r = next(x for x in rows if x["cv_rule"] == "all_fields" and x["bar"] == 1.020
                 and x["effect"] == 0.02 and x["m"] == m)
        print(f"  +2% at bar 1.020, m={m}: p={r['p_pass']:.3f} draws={r['expected_draws']:.2f}")


main()
