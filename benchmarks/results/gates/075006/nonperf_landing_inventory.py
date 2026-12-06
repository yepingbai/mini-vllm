"""Which cycles landed source code without ever running a gate, and how is that recorded?

The gate is the only acceptance mechanism in RELEASE_STANDARD, but `docs/SCHEDULED_CYCLE_PROMPT.md:76`
lets a round skip it when every lane's measured ceiling is under the bar. Nothing in the docs says
what such a round may then *land*: historically three cycles edited `mini_vllm/` and shipped on
prerelease in a `release: <run_id> ... (rejected cycle, no gate)` commit while the ledger records
`kind: no_gate`, `decision: rejected`. `no_gate` reads as "nothing measured, nothing changed" in the
registry, trend and dashboard, so a reader cannot tell a landed correctness fix from an empty round.

This inventories every such landing from git itself (not from prose): for each ledger row, does
prerelease contain a `release: <run_id>` commit, and did that commit touch the timed path
(`mini_vllm/`, `benchmarks/bench_gate.py`, `scripts/run_gate.py`)?
"""
import json, subprocess, pathlib, re

ROOT = pathlib.Path("/data/home/lucasbai/code/mini-vllm")
TIMED = ("mini_vllm/", "benchmarks/bench_gate.py", "scripts/run_gate.py")


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=False).stdout


log = git("log", "--format=%h\t%s", "prerelease")
commits = [line.split("\t", 1) for line in log.strip().splitlines() if "\t" in line]
by_run = {}
for sha, subj in commits:
    m = re.match(r"release: (\S+)", subj)
    if m:
        by_run.setdefault(m.group(1), []).append((sha, subj))

rows = []
for p in sorted((ROOT / "benchmarks/ledger").glob("*.json")):
    try:
        d = json.load(open(p))
    except Exception:
        continue
    run = d.get("run_id") or p.stem
    kind = d.get("kind")
    if kind == "gate_comparison":
        continue
    landed = []
    for sha, subj in by_run.get(run, []):
        files = [f for f in git("show", "--name-only", "--format=", sha).splitlines() if f.strip()]
        timed = sorted({f.split("/")[0] + "/" if "/" in f else f for f in files
                        if any(f == t or f.startswith(t) for t in TIMED)})
        landed.append({"commit": sha, "subject": subj, "files": len(files),
                       "timed_path_dirs": timed})
    rows.append({"run_id": run, "kind": kind, "decision": d.get("decision"),
                 "landed_release_commits": landed})

touching = [r for r in rows if any(c["timed_path_dirs"] for c in r["landed_release_commits"])]
no_gate_with_source = [r for r in rows if r["kind"] == "no_gate"
                       and any(c["timed_path_dirs"] for c in r["landed_release_commits"])]
out = {
    "cycle": "075006",
    "question": "can a cycle land source code with no gate, and what does the ledger call it?",
    "prerelease_head": git("rev-parse", "prerelease").strip(),
    "summary": {
        "ledger_rows_scanned": len(rows),
        "rows_with_release_commit": sum(1 for r in rows if r["landed_release_commits"]),
        "rows_whose_release_commit_touched_timed_path": len(touching),
        "no_gate_rows_that_changed_the_timed_path": len(no_gate_with_source),
    },
    "timed_path_landers": touching,
    "reading": ("a `release: <run_id> ... (rejected cycle, no gate)` commit is the de facto landing "
                "path for a gate-inert correctness fix: it is a single-parent commit straight onto "
                "prerelease, the ledger row is kind=no_gate/decision=rejected, and no artifact "
                "records what the fix was admitted on. The prompt's escape clause (line 76) only "
                "permits skipping the gate; it says nothing about what may then land, so the "
                "admission test lives entirely in the prose of that row's `reason`."),
}
# timed_path_dirs is only a coarse prefix list; keep per-file detail for the timed ones so the
# claim is auditable without re-running git.
for r in touching:
    for c in r["landed_release_commits"]:
        if c["timed_path_dirs"]:
            c["timed_files"] = sorted(set(f for f in git("show", "--name-only", "--format=", c["commit"]).splitlines()
                                          if any(f == t or f.startswith(t) for t in TIMED)))
json.dump(out, open(ROOT / "benchmarks/results/gates/075006/nonperf_landing_inventory.json", "w"), indent=1)

print("ledger rows:", out["summary"]["ledger_rows_scanned"],
      " with release commit:", out["summary"]["rows_with_release_commit"])
print("touched timed path:", out["summary"]["rows_whose_release_commit_touched_timed_path"],
      " of which kind=no_gate:", out["summary"]["no_gate_rows_that_changed_the_timed_path"])
for r in touching:
    for c in r["landed_release_commits"]:
        if c["timed_path_dirs"]:
            print(f'  {r["run_id"]} {c["commit"]} kind={r["kind"]} decision={r["decision"]} '
                  f'timed={c.get("timed_files")}')
