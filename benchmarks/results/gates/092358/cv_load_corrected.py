"""Correct 091850's CV-vs-load table for duplicate gate dirs and unknown candidates.

091850 bucketed 62 gate dirs by closing loadavg[0] and excluded "thread-widen"
candidates by matching the dir id against a ledger row.  Two defects surfaced in
`092358`:

  1. several cycles exist as TWO gate dirs -- the bare `HHMMSS` id and a
     `YYYYMMDD-HHMMSS` id with the same perf_index (re-recorded runs);
  2. the `YYYYMMDD-*` duplicate has no ledger row, so the id lookup silently
     classified it as a plain 8-thread candidate.

The high-load side of the 091850 table was therefore populated by duplicates of
widen cycles -- exactly the confound the table claimed to exclude.  This script:

  * classifies a run by matching its perf_index to a ledger row (tolerance
    1e-4) and reading that row's text, so datetime-style dirs get classified;
  * de-duplicates runs with the same (perf_index, per-round perf_index) series
    (same cycle recorded twice), keeping the ledger-backed copy;
  * re-buckets CV trips by closing L1 on the surviving set and reports how much
    of the original table was unclassifiable.

Read-only.  Writes only its own JSON next to itself.
"""

import glob
import json
import os
import statistics as st

ROOT = "/data/home/lucasbai/code/mini-vllm"
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "cv_load_corrected.json")
CV_LIMIT = 0.08
CASES = ("decode_b1", "decode_b8", "prefill_512")
WIDEN_KEYS = ("widen", "runtime-threads", "thd-", "prefill-", "threads to", "24 threads", "32 thread")


def ledgers():
    out = []
    for p in glob.glob(os.path.join(ROOT, "benchmarks/ledger/*.json")):
        try:
            x = json.load(open(p))
        except Exception:
            continue
        x["_id"] = x.get("run_id") or os.path.basename(p)[:-5]
        out.append(x)
    return out


def text_of(x):
    return " ".join(str(x.get(k) or "") for k in ("reason", "proposal_id", "tl_signoff")).lower()


def load_runs():
    runs = []
    for p in sorted(glob.glob(os.path.join(ROOT, "benchmarks/results/gates/*/comparison.json"))):
        d = json.load(open(p))
        prov = d.get("provenance") or {}
        end = prov.get("env_end") or d.get("loadavg")
        m = d.get("metrics") or {}
        if not end or not all(k in m for k in CASES):
            continue
        cvs = []
        for case in CASES:
            for side in ("baseline", "candidate"):
                it = m[case].get(side) or {}
                for key in ("primary_tok_s_cv", "ttft_cv"):
                    if it.get(key) is not None:
                        cvs.append(float(it[key]))
        rounds = tuple(round(r["perf_index"], 4) for r in (d.get("rounds") or []) if r.get("perf_index") is not None)
        runs.append({
            "run_id": d.get("run_id"), "L1": float(end[0]), "L15": float(end[2]),
            "pi": d.get("perf_index"), "max_cv": max(cvs) if cvs else None,
            "breach": bool(cvs) and max(cvs) > CV_LIMIT, "rounds_sig": rounds,
        })
    return runs


def classify(run, led):
    if run["pi"] is None:
        return "unknown", []
    hits = [x for x in led if isinstance(x.get("perf_index"), (int, float))
            and abs(float(x["perf_index"]) - float(run["pi"])) < 1e-4]
    if not hits:
        return "unknown", []
    widen = any(any(k in text_of(x) for k in WIDEN_KEYS) for x in hits)
    return ("widen" if widen else "plain"), [x["_id"] for x in hits]


def bucket(rows, edges):
    out = []
    for lo, hi in edges:
        sel = [r for r in rows if lo <= r["L1"] < hi]
        if not sel:
            continue
        out.append({"range": f"[{lo},{hi})", "n": len(sel),
                    "breaches": sum(r["breach"] for r in sel),
                    "rate": round(sum(r["breach"] for r in sel) / len(sel), 3)})
    return out


def main():
    led = ledgers()
    runs = load_runs()
    for r in runs:
        r["cls"], r["ledger_ids"] = classify(r, led)

    # de-duplicate: same (pi, rounds) signature == same cycle recorded twice
    seen, keep = {}, []
    for r in sorted(runs, key=lambda r: (r["cls"] == "unknown", r["run_id"])):
        sig = (round(float(r["pi"]), 4) if r["pi"] is not None else None, r["rounds_sig"])
        if sig in seen:
            seen[sig]["dupes"].append(r["run_id"])
            continue
        r["dupes"] = []
        seen[sig] = r
        keep.append(r)

    out = {"n_dirs": len(runs), "n_after_dedupe": len(keep),
           "dup_groups": [{"run_id": r["run_id"], "dupes": r["dupes"]} for r in keep if r["dupes"]],
           "class_counts": {}, "runs": keep}
    for c in ("plain", "widen", "unknown"):
        out["class_counts"][c] = sum(1 for r in keep if r["cls"] == c)
    print(f"gate dirs={len(runs)}  after dedupe={len(keep)}  classes={out['class_counts']}")

    plain = [r for r in keep if r["cls"] == "plain"]
    edges = [(0, 8), (8, 10), (10, 12), (12, 99)]
    out["plain_by_L1"] = bucket(plain, edges)
    print("\nplain (ledger-classified 8-thread candidates) by closing L1:")
    for b in out["plain_by_L1"]:
        print(f"  L1 {b['range']:>9} n={b['n']:>2} breaches={b['breaches']:>2} rate={b['rate']}")

    allr = keep
    out["all_by_L1"] = bucket(allr, edges)
    print("\nall deduped runs (classes mixed) by closing L1:")
    for b in out["all_by_L1"]:
        print(f"  L1 {b['range']:>9} n={b['n']:>2} breaches={b['breaches']:>2} rate={b['rate']}")

    wide = [r for r in keep if r["cls"] == "widen"]
    out["widen_by_L1"] = bucket(wide, edges)
    print("\nwiden candidates by closing L1 (their own load is by design):")
    for b in out["widen_by_L1"]:
        print(f"  L1 {b['range']:>9} n={b['n']:>2} breaches={b['breaches']:>2} rate={b['rate']}")

    unk = [r for r in keep if r["cls"] == "unknown"]
    out["unknown_by_L1"] = bucket(unk, edges)
    print("\nunclassifiable (no ledger row at that perf_index):")
    for b in out["unknown_by_L1"]:
        print(f"  L1 {b['range']:>9} n={b['n']:>2} breaches={b['breaches']:>2} rate={b['rate']}")

    print("\ndup groups:")
    for g in out["dup_groups"]:
        print(f"  {g['run_id']} + {g['dupes']}")

    with open(OUT, "w") as f:
        json.dump(out, f, indent=1, ensure_ascii=False)
    print("\nwrote", OUT)


if __name__ == "__main__":
    main()
