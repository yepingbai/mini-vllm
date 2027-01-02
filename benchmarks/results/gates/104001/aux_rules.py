"""Which auxiliary gate rule is worth changing?

For every archived gate draw we have the recorded failure_reasons strings. Each reason is
attributable to exactly one rule family, so a rule change can be evaluated as a
counterfactual: drop the reasons of that family and see whether the draw would then pass.

Two sides are reported:
  rescued  - draws that cleared the bar (perf_index >= 1.03) but were rejected; these are
             the would-be winners (103001: 14 of them).
  cost     - draws whose implied true effect is below 1.0 (i.e. no real win) that the same
             relaxation would newly accept.

Read-only, string-based. It does not re-execute decide(), so it trusts the recorded
failure_reasons to be exhaustive; that assumption is stated in the doc.
"""
import glob
import json
import math
import os
import re
import statistics

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "aux_rules.json")
SE_CURRENT = 0.01081
SHRINK_MEAN = (1.0264, 0.927)  # from 103001: mean pi, shrinkage toward the mean

CV_BASE = re.compile(r"\.baseline\.\w*_cv=")
CV_CAND = re.compile(r"\.candidate\.\w*_cv=")
CV_TTFT = re.compile(r"\.(baseline|candidate)\.ttft_cv=")
CV_TOKS = re.compile(r"\.(baseline|candidate)\.primary_tok_s_cv=")
FLOOR = re.compile(r"_\w*regressed:")
ROUNDS = re.compile(r"rounds_not_consistent")

RULES = {
    "ignore_baseline_cv": lambda s: bool(CV_BASE.search(s)),
    "ignore_ttft_cv": lambda s: bool(CV_TTFT.search(s)),
    "ignore_tok_s_cv": lambda s: bool(CV_TOKS.search(s)),
    "ignore_candidate_cv": lambda s: bool(CV_CAND.search(s)),
    "ignore_all_cv": lambda s: bool(CV_BASE.search(s) or CV_CAND.search(s)),
    "ignore_floors": lambda s: bool(FLOOR.search(s)),
    "ignore_rounds": lambda s: bool(ROUNDS.search(s)),
    "ignore_all_aux": lambda s: bool(CV_BASE.search(s) or CV_CAND.search(s) or FLOOR.search(s) or ROUNDS.search(s)),
}


def true_effect(pi):
    mean, shrink = SHRINK_MEAN
    return mean + (pi - mean) * shrink


def load():
    rows = []
    for p in sorted(glob.glob("benchmarks/ledger/*.json")):
        try:
            d = json.load(open(p))
        except Exception:
            continue
        if isinstance(d, dict) and d.get("kind") == "gate_comparison" and d.get("perf_index"):
            rows.append(d)
    return rows


def main():
    rows = load()
    bar_clearers = [d for d in rows if d["perf_index"] >= 1.03 and d["decision"] != "accepted"]
    nulls = [d for d in rows if true_effect(d["perf_index"]) < 1.0]

    table = {}
    for name, is_rule in RULES.items():
        rescued, cost = [], []
        for d in bar_clearers:
            reasons = [s for s in (d.get("failure_reasons") or []) if not is_rule(str(s))]
            if not reasons:
                rescued.append(d["run_id"])
        for d in nulls:
            reasons = [s for s in (d.get("failure_reasons") or []) if not is_rule(str(s))]
            if not reasons:
                cost.append(d["run_id"])
        table[name] = {
            "rescued_would_be_winners": len(rescued),
            "rescued_ids": rescued,
            "wrongly_accepted_nulls": len(cost),
            "wrongly_accepted_ids": cost,
            "net": len(rescued) - len(cost),
            "rescue_per_cost": round(len(rescued) / len(cost), 2) if cost else None,
        }

    # how many bar-clearers each rule blocks alone (the rule is the ONLY blocker)
    only = {}
    for name, is_rule in RULES.items():
        ids = []
        for d in bar_clearers:
            reasons = [str(s) for s in (d.get("failure_reasons") or [])]
            if not reasons:
                continue
            if all(is_rule(s) for s in reasons):
                ids.append(d["run_id"])
        only[name] = {"sole_blocker_for": len(ids), "ids": ids}

    summary = {
        "draws": len(rows),
        "bar_clearers_not_accepted": len(bar_clearers),
        "null_draws_true_below_1.0": len(nulls),
        "counterfactuals": table,
        "sole_blocker": only,
        "ranking_by_net": sorted(
            ((k, v["net"], v["rescued_would_be_winners"], v["wrongly_accepted_nulls"]) for k, v in table.items()),
            key=lambda t: -t[1],
        ),
        "note": "string-based counterfactual; assumes failure_reasons is exhaustive for each draw.",
    }
    json.dump({"summary": summary, "bar_clearers": [d["run_id"] for d in bar_clearers]}, open(OUT, "w"), indent=2, sort_keys=True)
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
