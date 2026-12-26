"""Same-tree redraw audit: group ledger rows by the *tree object* of their branch.

If two runs have the same `git rev-parse <branch>^{tree}` the candidate code is
bit-identical, so any difference in `perf_index` or in the accept/reject verdict is
instrument noise, not a code difference. Read-only.
"""
import glob
import json
import os
import statistics
import subprocess

LEDGER = "benchmarks/ledger"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "same_tree_draws.json")
TREES = ("accepted", "rejected", "inconclusive")


def branch_trees():
    out = subprocess.run(
        ["git", "for-each-ref", "--format=%(refname:short) %(objectname) %(tree)"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    trees = {}
    for line in out.splitlines():
        parts = line.split()
        if len(parts) != 3:
            continue
        name, commit, tree = parts
        trees[name] = {"commit": commit, "tree": tree}
    return trees


def main():
    trees = branch_trees()
    rows = []
    for path in sorted(glob.glob(os.path.join(LEDGER, "*.json"))):
        try:
            row = json.load(open(path))
        except Exception:
            continue
        if not isinstance(row, dict) or row.get("decision") not in TREES:
            continue
        # only rows that actually ran a gate: no_gate rows carry a placeholder pi=1.0
        if row.get("kind") != "gate_comparison" or row.get("perf_index") is None:
            continue
        ref = trees.get(row.get("branch") or "")
        if not ref:
            continue
        rows.append(
            {
                "run_id": row.get("run_id"),
                "branch": row.get("branch"),
                "decision": row.get("decision"),
                "perf_index": row.get("perf_index"),
                "failure_reasons": row.get("failure_reasons") or [],
                "round_perf_index": [r.get("perf_index") for r in (row.get("rounds") or [])],
                "tree": ref["tree"],
                "commit": ref["commit"],
            }
        )

    groups = {}
    for r in rows:
        groups.setdefault(r["tree"], []).append(r)

    multi = []
    for tree, members in groups.items():
        if len(members) < 2:
            continue
        # only groups whose verdicts differ, or whose perf_index spread is material
        pis = [m["perf_index"] for m in members if m["perf_index"] is not None]
        decisions = sorted({m["decision"] for m in members})
        spread = (max(pis) - min(pis)) if len(pis) > 1 else 0.0
        multi.append(
            {
                "tree": tree,
                "draws": len(members),
                "decisions": decisions,
                "verdict_flip": len(decisions) > 1,
                "perf_index_min": min(pis) if pis else None,
                "perf_index_max": max(pis) if pis else None,
                "perf_index_spread": spread,
                "members": sorted(members, key=lambda m: (m["perf_index"] or 0)),
            }
        )
    multi.sort(key=lambda g: (-g["draws"], -g["perf_index_spread"]))

    flips = [g for g in multi if g["verdict_flip"]]
    summary = {
        "ledger_rows_with_live_branch": len(rows),
        "distinct_trees": len(groups),
        "trees_measured_more_than_once": len(multi),
        "trees_with_verdict_flip": len(flips),
        "max_draws_of_one_tree": max((g["draws"] for g in multi), default=0),
        "max_perf_index_spread": max((g["perf_index_spread"] for g in multi), default=0.0),
        "flip_examples": [
            {
                "tree": g["tree"][:12],
                "draws": g["draws"],
                "decisions": g["decisions"],
                "pi_min": round(g["perf_index_min"], 4) if g["perf_index_min"] else None,
                "pi_max": round(g["perf_index_max"], 4) if g["perf_index_max"] else None,
                "runs": [m["run_id"] for m in g["members"]],
            }
            for g in flips[:10]
        ],
    }
    json.dump({"summary": summary, "groups": multi}, open(OUT, "w"), indent=2, sort_keys=True)
    print(json.dumps(summary, indent=2, sort_keys=True))
    for g in multi[:8]:
        print(
            "\ntree %s draws=%d pi %s..%s decisions=%s"
            % (
                g["tree"][:12],
                g["draws"],
                g["perf_index_min"] and round(g["perf_index_min"], 4),
                g["perf_index_max"] and round(g["perf_index_max"], 4),
                ",".join(g["decisions"]),
            )
        )
        for m in g["members"]:
            print(
                "  %-14s %-12s pi=%-8s %s"
                % (
                    m["run_id"],
                    m["decision"],
                    "-" if m["perf_index"] is None else round(m["perf_index"], 4),
                    "; ".join(m["failure_reasons"])[:100],
                )
            )


if __name__ == "__main__":
    main()
