"""What would the decision-field-only CV rule have done to the archived verdicts?

docs/ANALYSIS_CV_FIELD_ATTRIBUTION.md showed that 4 of 6 refused A/A draws were refused by
decode_b1/baseline/ttft, a field that never enters perf_index (run_gate.py:451 uses
primary_tok_s for the two decode cases).  Loosening a rule always looks free until it is
replayed against the recorded verdicts, so this script replays every archived draw that has
a comparison.json under BOTH rules and reports

  * the shipped verdict (the recorded failure_reasons, unchanged)
  * the verdict under "CV only on decision fields" (drop decode_b1/decode_b8 ttft_cv reasons,
    keep every other reason byte-identical)
  * whether the rule change would have turned a same-code A/A draw into an ACCEPTANCE --
    the only way this change can cost anything

Read-only: opens archived comparison.json, runs no benchmark.
"""

from __future__ import annotations

import json
import os
import re
import statistics as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
GATES = os.path.join(ROOT, "benchmarks", "results", "gates")

AA_IDS = ["gate_aa", "gate_aa105009", "gate_aa3", "gate_aa4", "110003", "111224",
          "113627", "122003", "200739", "231304", "114004", "122008", "123009",
          "125002", "130001"]
DROP_CV = re.compile(r"^(decode_b1|decode_b8)\.(baseline|candidate)\.ttft_cv=")


def classify(reasons):
    cv = [r for r in reasons if "_cv=" in r]
    other = [r for r in reasons if "_cv=" not in r]
    dropped = [r for r in cv if DROP_CV.match(r)]
    kept_cv = [r for r in cv if not DROP_CV.match(r)]
    return cv, other, dropped, kept_cv


def main():
    rows = []
    for rid in AA_IDS:
        path = os.path.join(GATES, rid, "comparison.json")
        if not os.path.exists(path):
            continue
        c = json.load(open(path))
        reasons = list(c.get("failure_reasons") or [])
        cv, other, dropped, kept_cv = classify(reasons)
        shipped_reject = bool(reasons)
        loose_reasons = other + kept_cv
        loose_reject = bool(loose_reasons)
        rounds = [r.get("perf_index") for r in (c.get("rounds") or []) if r.get("perf_index") is not None]
        rows.append({
            "draw": rid,
            "perf_index": c.get("perf_index"),
            "median_round_pi": round(st.median(rounds), 6) if rounds else None,
            "shipped_reject": shipped_reject,
            "shipped_verdict": "rejected" if shipped_reject else "accepted",
            "cv_reasons": cv,
            "dropped_reasons": dropped,
            "loose_verdict": "rejected" if loose_reject else "accepted",
            "loose_reasons": loose_reasons,
            "verdict_changed": (shipped_reject and not loose_reject),
            "pi_above_bar": bool(c.get("perf_index") and c["perf_index"] >= 1.03),
        })

    changed = [r for r in rows if r["verdict_changed"]]
    false_accepts = [r for r in changed if r["pi_above_bar"]]
    out = {
        "n_draws": len(rows),
        "shipped_rejections": sum(r["shipped_reject"] for r in rows),
        "loose_rejections": sum(r["loose_verdict"] == "rejected" for r in rows),
        "verdicts_changed": [r["draw"] for r in changed],
        "changed_with_pi_above_bar": [r["draw"] for r in false_accepts],
        "changed_rows": changed,
        "rows": rows,
        "verdict": (
            "the decision-field-only rule changes %d verdicts and %d of them would have been a "
            "same-code ACCEPTANCE" % (len(changed), len(false_accepts))
        ),
    }
    json.dump(out, open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                     "verdict_replay.json"), "w"), indent=1, sort_keys=True)
    print(f"draws={len(rows)} shipped_rej={out['shipped_rejections']} loose_rej={out['loose_rejections']}")
    print("changed:", out["verdicts_changed"], "-> false accepts:", out["changed_with_pi_above_bar"])
    for r in rows:
        print(f"  {r['draw']:>12} pi={r['perf_index']:.4f} shipped={r['shipped_verdict']:>8} "
              f"loose={r['loose_verdict']:>8} dropped={len(r['dropped_reasons'])} "
              f"kept={len(r['loose_reasons'])}")
    print("verdict:", out["verdict"])


main()
