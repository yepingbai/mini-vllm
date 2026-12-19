"""Audit the "re-run an archived near-miss on a fresh draw" shortcut.

Motivation: after a run of rejections the cheapest-looking way to a landing is
to take an old gate row that already cleared ``perf_index >= 1.03`` and was
refused on one noisy cell, and spend one fresh 4-round draw on it.  200 s looks
cheap next to a code change that has to earn 3%.

This script answers, from the ledger alone, whether any such row exists:

  * every row with ``perf_index >= 1.03`` that was *not* merged (the near-miss
    pool), and the failure reasons it was refused on;
  * which of those failed *only* because of a single per-cell CV reason -- the
    shape of ``111224``, where the measurement refused a candidate the point
    estimate liked;
  * a reason-family classification, so "environmental only" (a dirty worktree,
    a missing sample) can be separated from "the measurement said the effect is
    not there" (CV, floors, round consistency).

Run: python archive_retry_audit.py
"""

import json
import os
import re
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
# benchmarks/results/gates/<run>/<this file> -> repo root is four levels up.
ROOT = HERE
for _ in range(4):
    ROOT = os.path.dirname(ROOT)
LEDGER = os.path.join(ROOT, "benchmarks", "ledger")

BAR = 1.03
ACCEPTED = {"accepted", "merged", "landed"}

FAMILIES = [
    ("worktree", re.compile(r"candidate_worktree_dirty|worktree")),
    ("samples", re.compile(r"min_samples|primary_metric_missing|rounds_incomplete")),
    ("cell_cv", re.compile(r"\.(ttft|primary_tok_s)_cv")),
    ("case_floor", re.compile(r"_regressed")),
    ("index", re.compile(r"perf_index=")),
    ("rounds", re.compile(r"rounds_not_consistent")),
    ("accuracy", re.compile(r"acc|accuracy")),
]


def family_of(reason: str) -> str:
    for name, pat in FAMILIES:
        if pat.search(reason):
            return name
    return "other"


def main() -> dict:
    rows = []
    for name in sorted(os.listdir(LEDGER)):
        if not name.endswith(".json"):
            continue
        with open(os.path.join(LEDGER, name)) as fh:
            row = json.load(fh)
        rows.append(row)

    accepted = [r for r in rows if str(r.get("decision", "")).lower() in ACCEPTED]
    near = [r for r in rows if float(r.get("perf_index") or 0.0) >= BAR and r not in accepted]

    pool = []
    single_cv = []
    for r in near:
        reasons = r.get("_failure_reasons") or r.get("failure_reasons") or []
        if not reasons:
            # The ledger stores the human reason string; recover the machine
            # reasons from the recorded comparison when the row has one.
            cmp_path = os.path.join(ROOT, "benchmarks", "results", "gates", str(r.get("run_id")), "comparison.json")
            if os.path.exists(cmp_path):
                with open(cmp_path) as fh:
                    reasons = json.load(fh).get("failure_reasons") or []
        fams = sorted({family_of(x) for x in reasons})
        entry = {
            "run_id": r.get("run_id"),
            "perf_index": r.get("perf_index"),
            "branch": r.get("branch"),
            "proposal_id": r.get("proposal_id"),
            "decision": r.get("decision"),
            "reasons": reasons,
            "families": fams,
            "environmental_only": fams in ([], ["worktree"], ["samples"], ["worktree", "samples"]),
            "cv_only": fams == ["cell_cv"],
            "n_cv_reasons": sum(1 for x in reasons if family_of(x) == "cell_cv"),
        }
        pool.append(entry)
        if entry["cv_only"] and entry["n_cv_reasons"] == 1:
            single_cv.append(entry)

    out = {
        "ledger_rows": len(rows),
        "accepted_rows": len(accepted),
        "near_miss_pool": len(pool),
        "family_counts": dict(Counter(f for e in pool for f in e["families"])),
        "environmental_only": [e for e in pool if e["environmental_only"]],
        "single_cv_only": single_cv,
        "pool": pool,
        "bar": BAR,
    }
    return out


if __name__ == "__main__":
    res = main()
    with open(os.path.join(HERE, "archive_retry_audit.json"), "w") as fh:
        json.dump(res, fh, indent=2, sort_keys=True)
    print(f"ledger rows {res['ledger_rows']} | accepted {res['accepted_rows']} | near-miss pool {res['near_miss_pool']}")
    print("failure families across the pool:", res["family_counts"])
    print(f"environmental-only rejects: {len(res['environmental_only'])}")
    for e in res["single_cv_only"]:
        print(f"  single-CV {e['run_id']} pi={e['perf_index']:.4f} {e['reasons']} {e['branch']}")
