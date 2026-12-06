"""Read-only inventory of unmerged cycle branches + ledger cross-reference.

Answers two questions the calibration debate (docs/PROPOSAL_GATE_CALIBRATION.md)
keeps raising but never quantified:

  1. What is actually sitting on the ~350 `bench-dev-improved-*` branches the
     contract forbids deleting?  For each: tip, age, commits ahead of
     `prerelease`, whether the branch still carries a patch that is NOT already
     in `prerelease` (git cherry patch-id test), and which paths it touches.
  2. Of the *gate* cycles that were rejected, how many had a point estimate
     inside the band the weaker instrument (option E: 1.02 @ 8 rounds) or the
     current one (A: 1.03 @ 4) could have certified?  i.e. how much rejected
     work is "recoverable" if the human votes for more power.

Read-only: runs `git` plumbing, reads benchmarks/ledger/*.json.  Writes only
its own JSON next to itself.
"""

import json
import os
import subprocess
import sys
from collections import Counter, defaultdict

REPO = "/data/home/lucasbai/code/mini-vllm"
BASE = "prerelease"
LEDGER = os.path.join(REPO, "benchmarks", "ledger")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "branch_inventory.json")

# paths that mean "this branch carries an inference-code change" vs pure
# ledger/docs/evidence bookkeeping.
CODE_PREFIXES = ("mini_vllm/", "benchmarks/bench_gate.py", "scripts/run_gate.py")


def git(*args, check=True):
    p = subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True)
    if check and p.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {p.stderr.strip()}")
    return p.stdout


def heads():
    out = git("for-each-ref", "--format=%(refname:short)\t%(objectname)\t%(committerdate:iso-strict)\t%(subject)", "refs/heads")
    rows = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) < 4:
            continue
        rows.append({"name": parts[0], "sha": parts[1], "date": parts[2], "subject": "\t".join(parts[3:])})
    return rows


def ledger_rows():
    rows = {}
    for fn in os.listdir(LEDGER):
        if not fn.endswith(".json"):
            continue
        try:
            d = json.load(open(os.path.join(LEDGER, fn)))
        except Exception:
            continue
        rid = d.get("run_id") or fn[:-5]
        rows[rid] = {
            "run_id": rid,
            "kind": d.get("kind"),
            "decision": d.get("decision"),
            "perf_index": d.get("perf_index"),
            "branch": d.get("branch"),
            "proposal_id": d.get("proposal_id"),
            "reason": (d.get("reason") or "")[:220],
            "created_at": d.get("created_at"),
            "gate_artifact": d.get("gate_artifact"),
        }
    return rows


def run_id_of(branch):
    # bench-dev-improved-<HHMMSS>-agent1  (also tolerate suffixes)
    stem = branch.replace("bench-dev-improved-", "", 1)
    return stem.split("-")[0]


def main():
    rows = heads()
    led = ledger_rows()
    inv = []
    for r in rows:
        name = r["name"]
        if name in ("main", BASE):
            continue
        ahead = behind = None
        p = subprocess.run(
            ["git", "rev-list", "--left-right", "--count", f"{BASE}...{name}"],
            cwd=REPO, capture_output=True, text=True,
        )
        if p.returncode == 0:
            behind, ahead = (int(x) for x in p.stdout.split())
        # patch-id test: commits on the branch whose patch is not in BASE
        cherry = git("cherry", BASE, name, check=False).strip().splitlines()
        unlanded = [c for c in cherry if c.startswith("+")]
        unlanded_shas = [c.split()[1] for c in unlanded] if unlanded else []
        files = []
        if unlanded_shas:
            files = sorted({f for s in unlanded_shas for f in git("show", "--name-only", "--format=", s).splitlines() if f})
        code = [f for f in files if f.startswith(CODE_PREFIXES)]
        rid = run_id_of(name)
        lr = led.get(rid)
        inv.append({
            **r,
            "run_id": rid,
            "ahead": ahead,
            "behind": behind,
            "unlanded_commits": len(unlanded_shas),
            "unlanded_files": files,
            "code_files": code,
            "has_code": bool(code),
            "ledger": lr,
        })

    branch_by_rid = {x["run_id"]: x for x in inv}

    # ---- summary 1: branch state -------------------------------------------
    st = Counter()
    for x in inv:
        if x["has_code"]:
            st["carries unlanded code"] += 1
        elif x["unlanded_commits"]:
            st["unlanded bookkeeping only"] += 1
        else:
            st["fully landed (patch-id)"] += 1
    code_branches = sorted([x for x in inv if x["has_code"]], key=lambda x: x["date"])

    # ---- summary 2: ledgers -------------------------------------------------
    kinds = Counter(v["kind"] for v in led.values())
    decisions = Counter(v["decision"] for v in led.values())

    # gate cycles only: real measured perf_index
    gated = [v for v in led.values() if v["kind"] != "no_gate" and isinstance(v["perf_index"], (int, float))]
    bands = defaultdict(list)
    for v in gated:
        pi = float(v["perf_index"])
        if pi >= 1.03:
            b = ">=1.03 (certified then, but no merge => failed another gate)"
        elif pi >= 1.02:
            b = "[1.02,1.03) E-band"
        elif pi >= 1.01:
            b = "[1.01,1.02) sub-E band"
        elif pi >= 1.0:
            b = "[1.00,1.01) noise-positive"
        else:
            b = "<1.00 (slower)"
        bands[b].append({"run_id": v["run_id"], "perf_index": round(pi, 4), "decision": v["decision"],
                         "proposal_id": v["proposal_id"], "branch_still_unlanded": bool(
                             branch_by_rid.get(v["run_id"], {}).get("has_code"))})

    # recoverable = rejected gated cycles whose branch still holds unlanded code,
    # ranked by point estimate.
    recoverable = []
    for v in gated:
        if v["decision"] in ("accepted", "merged"):
            continue
        b = branch_by_rid.get(v["run_id"])
        if not b or not b["has_code"]:
            continue
        recoverable.append({
            "run_id": v["run_id"], "perf_index": round(float(v["perf_index"]), 4),
            "branch": v["branch"], "proposal_id": v["proposal_id"],
            "date": b["date"], "code_files": b["code_files"][:6],
            "reason": v["reason"],
        })
    recoverable.sort(key=lambda x: -x["perf_index"])

    out = {
        "generated_at": None,
        "base": BASE,
        "base_sha": git("rev-parse", BASE).strip(),
        "n_heads": len(rows),
        "n_cycle_branches": len(inv),
        "branch_state": dict(st),
        "ledger_kinds": dict(kinds),
        "ledger_decisions": dict(decisions),
        "n_gated_cycles": len(gated),
        "perf_index_bands": {k: {"n": len(v), "cycles": sorted(v, key=lambda x: -x["perf_index"])} for k, v in bands.items()},
        "recoverable_rejected": recoverable,
        "branches_with_code": code_branches,
        "branches": inv,
    }
    out["generated_at"] = subprocess.run(["date", "+%Y-%m-%dT%H:%M:%S%z"], capture_output=True, text=True).stdout.strip()
    with open(OUT, "w") as f:
        json.dump(out, f, indent=1, ensure_ascii=False)

    print(f"heads={len(rows)} cycle_branches={len(inv)} gated_cycles={len(gated)}")
    print("branch_state:", dict(st))
    print("ledger_kinds:", dict(kinds))
    print("ledger_decisions:", dict(decisions))
    print("\nperf_index bands (gated):")
    for k in sorted(bands, key=lambda k: -len(bands[k])):
        print(f"  {k:52s} n={len(bands[k]):4d}")
    print(f"\nrecoverable (rejected, branch still has unlanded code): {len(recoverable)}")
    for x in recoverable[:15]:
        print(f"  {x['run_id']}  pi={x['perf_index']:.4f}  {','.join(x['code_files'][:2])}")
    print(f"\nbranches carrying unlanded code: {len(code_branches)}")
    for x in code_branches:
        print(f"  {x['name']}  {x['date'][:10]}  files={len(x['code_files'])}  {x['code_files'][:2]}")
    print(f"\nwrote {OUT}")


if __name__ == "__main__":
    main()
