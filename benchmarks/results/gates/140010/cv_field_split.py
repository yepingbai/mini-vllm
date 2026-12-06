"""Which field makes --max-cv refuse a draw, and what would a per-field rule buy?

PROPOSAL_CV_DECOMPOSITION.md asks the human to split the CV limit per field
(ttft vs tok_s).  The vote has been argued qualitatively because nobody had
counted which field actually fires.  This script counts it on the 15 archived
same-code A/A draws, using run_gate's own estimator (cv() = pstdev/mean over the
8 samples of one case x side x field, limit 0.08) and reports the accept rate
each candidate CV rule would produce, plus the realized gate power that follows
(realized = accept_rate x P(z >= bar), the P(z >= bar) term taken from
docs/DECISION_PACKET_GATE.md section 7).

Read-only: opens archived comparison.json, runs no benchmark, changes nothing.
"""

from __future__ import annotations

import json
import math
import os
import statistics as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
GATES = os.path.join(ROOT, "benchmarks", "results", "gates")

CV_LIMIT = 0.08
CASES = ("decode_b1", "decode_b8", "prefill_512")
FIELDS = ("primary_tok_s", "ttft")
AA_IDS = ["gate_aa", "gate_aa105009", "gate_aa3", "gate_aa4", "110003", "111224",
          "113627", "122003", "200739", "231304", "114004", "122008", "123009",
          "125002", "130001"]


def cv(vals):
    m = st.mean(vals)
    if not m:
        return float("inf")
    return st.pstdev(vals) / m


def cells_of(comp):
    """[(case, side, field, cv)] for every measured cell of one draw."""
    out = []
    for case in CASES:
        block = (comp.get("metrics") or {}).get(case) or {}
        for side in ("baseline", "candidate"):
            side_block = block.get(side) or {}
            for field in FIELDS:
                vals = side_block.get(f"{field}_values")
                if not vals or len(vals) < 2:
                    continue
                out.append((case, side, field, cv(vals)))
    return out


def main():
    draws = []
    for rid in AA_IDS:
        path = os.path.join(GATES, rid, "comparison.json")
        if not os.path.exists(path):
            print("skip (no comparison.json):", rid)
            continue
        comp = json.load(open(path))
        cells = cells_of(comp)
        breach = [c for c in cells if c[3] > CV_LIMIT]
        draws.append({
            "id": rid,
            "cells": len(cells),
            "breach_cells": [{"case": c, "side": s, "field": f, "cv": round(v, 4)}
                             for c, s, f, v in breach],
            "max_cv_by_field": {f: round(max((c[3] for c in cells if c[2] == f), default=0.0), 4)
                                for f in FIELDS},
            "breach_any": bool(breach),
            "breach_tok_s": any(c[2] == "primary_tok_s" for c in breach),
            "breach_ttft": any(c[2] == "ttft" for c in breach),
        })

    n = len(draws)
    rules = {
        "shipped_all_fields": sum(d["breach_any"] for d in draws),
        "tok_s_and_ttft_only_ttft_dropped": sum(d["breach_tok_s"] for d in draws),
        "ttft_only_tok_s_dropped": sum(d["breach_ttft"] for d in draws),
        "no_cv_at_all": 0,
    }
    accept = {k: 1.0 - v / n for k, v in rules.items()}

    # P(z >= bar) for a true +2% candidate, from the refreshed frontier (SD_m at m=1 = 1.489%)
    sd1 = 0.01489
    pz = {bar: 0.5 * (1.0 - math.erf(((bar - 1.02) / sd1) / math.sqrt(2.0)))
          for bar in (1.030, 1.020, 1.015)}
    power = {rule: {f"{bar:.3f}": round(acc * p, 4) for bar, p in pz.items()}
             for rule, acc in accept.items()}

    # which cell fires most, and how far over the limit
    tally = {}
    for d in draws:
        for b in d["breach_cells"]:
            tally[(b["case"], b["side"], b["field"])] = tally.get((b["case"], b["side"], b["field"]), 0) + 1
    hot = sorted(({"case": k[0], "side": k[1], "field": k[2], "draws": v} for k, v in tally.items()),
                 key=lambda r: -r["draws"])
    overshoot = sorted((b["cv"] for d in draws for b in d["breach_cells"]), reverse=True)

    out = {
        "draws": draws,
        "n_draws": n,
        "cv_limit": CV_LIMIT,
        "breach_draws_by_rule": rules,
        "accept_rate_by_rule": accept,
        "p_pass_bar_given_effect_2pct": pz,
        "realized_power_2pct_by_rule": power,
        "hot_cells": hot,
        "breach_cv_max": overshoot[0] if overshoot else None,
        "breach_cv_median": round(st.median(overshoot), 4) if overshoot else None,
        "n_breach_cells": len(overshoot),
        "note": "power is an upper bound: it models the perf_index bar and the CV rule only, "
                "not the case floors, rounds_not_consistent or the accuracy set",
    }
    json.dump(out, open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                     "cv_field_split.json"), "w"), indent=1, sort_keys=True)
    print(f"n={n} breach draws by rule: {rules}")
    print(f"accept rate: { {k: round(v,4) for k,v in accept.items()} }")
    print("hot cells:", hot[:6])
    print("breach cv median/max:", out["breach_cv_median"], out["breach_cv_max"],
          "n_breach_cells:", out["n_breach_cells"])
    print("pz:", {f"{k:.3f}": round(v, 3) for k, v in pz.items()})
    print("realized power @1.030:", {k: v["1.030"] for k, v in power.items()})


main()
