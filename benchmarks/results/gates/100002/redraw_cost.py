"""What did the rejected gate draws cost, and which of those rejections could the
candidate have influenced?

Read-only scan of benchmarks/ledger/*.json (kind=gate_comparison). Failure reasons are
split into five classes so we can ask: "if the class the candidate cannot influence were
ignored, would the run have passed?"
"""
import glob
import json
import os
import re

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "redraw_cost.json")
CV = re.compile(r"\.(baseline|candidate)\.(\w*)_cv=")
FLOOR = re.compile(r"(\w+)_regressed:")
BAR = re.compile(r"perf_index|1\.03")
CLASSES = ("bar", "cv_baseline", "cv_candidate", "floor", "rounds", "other")


def classify(reasons):
    cls = {k: [] for k in CLASSES}
    for r in reasons:
        s = str(r)
        if "rounds_not_consistent" in s:
            cls["rounds"].append(s)
            continue
        m = CV.search(s)
        if m:
            cls["cv_baseline" if m.group(1) == "baseline" else "cv_candidate"].append(s)
            continue
        if FLOOR.search(s):
            cls["floor"].append(s)
            continue
        if BAR.search(s):
            cls["bar"].append(s)
            continue
        cls["other"].append(s)
    return cls


def main():
    rows = []
    for p in sorted(glob.glob("benchmarks/ledger/*.json")):
        try:
            d = json.load(open(p))
        except Exception:
            continue
        if isinstance(d, dict) and d.get("kind") == "gate_comparison":
            rows.append(d)

    out = []
    for d in rows:
        reasons = d.get("failure_reasons") or []
        cls = classify(reasons)
        rest = len(reasons) - len(cls["cv_baseline"])
        blocking = [k for k in CLASSES if k != "floor" and cls[k]]
        out.append(
            {
                "run_id": d.get("run_id"),
                "decision": d.get("decision"),
                "perf_index": d.get("perf_index"),
                "duration_s": d.get("gate_duration_s"),
                "reasons": reasons,
                "classes": cls,
                "passes_without_baseline_cv": bool(reasons) and rest == 0,
                "floor_only": bool(reasons) and not blocking,
            }
        )

    agg = {}

    def acc(key, pred):
        sel = [r for r in out if pred(r)]
        agg[key] = {
            "runs": len(sel),
            "gate_minutes": round(sum(r["duration_s"] or 0 for r in sel) / 60.0, 1),
            "run_ids": [r["run_id"] for r in sel],
        }

    acc("all_gate_rows", lambda r: True)
    acc("accepted", lambda r: r["decision"] == "accepted")
    acc("rejected", lambda r: r["decision"] == "rejected")
    acc("inconclusive", lambda r: r["decision"] == "inconclusive")
    acc("rejected_with_baseline_cv", lambda r: r["decision"] == "rejected" and r["classes"]["cv_baseline"])
    acc("rejected_only_by_baseline_cv", lambda r: r["decision"] == "rejected" and r["passes_without_baseline_cv"])
    acc("rejected_only_by_floor", lambda r: r["decision"] == "rejected" and r["floor_only"])
    acc("rejected_because_bar", lambda r: r["decision"] == "rejected" and r["classes"]["bar"])
    acc(
        "rejected_by_cv_any",
        lambda r: r["decision"] == "rejected" and (r["classes"]["cv_baseline"] or r["classes"]["cv_candidate"]),
    )
    acc("accepted_with_baseline_cv", lambda r: r["decision"] == "accepted" and r["classes"]["cv_baseline"])

    total = agg["all_gate_rows"]["gate_minutes"]
    summary = {
        "gate_rows": len(out),
        "gate_minutes_total": total,
        "gate_hours_total": round(total / 60.0, 1),
        "median_gate_s": sorted(r["duration_s"] for r in out)[len(out) // 2],
        "estimated_cycle_minutes_at_10min_budget": len(out) * 10,
        "buckets": agg,
        "share_of_gate_time_rejected_only_by_baseline_cv": round(
            agg["rejected_only_by_baseline_cv"]["gate_minutes"] / total, 3
        ),
    }
    json.dump({"summary": summary, "runs": out}, open(OUT, "w"), indent=2, sort_keys=True)
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
