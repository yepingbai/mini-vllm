"""Assert one published cycle really landed: ledger <-> versions <-> prerelease.

Read-only; safe from any bench branch (the branch is reported, never asserted).
Run after ``prelease_publish.py`` + ``git push origin prerelease``; before that
push it MUST exit 1 ("publish push not landed yet?") -- that is the go-push signal.
"""

from __future__ import annotations

import argparse, json, subprocess
from pathlib import Path

DECISIONS = {"accepted", "rejected", "inconclusive", "timeout", "skipped"}
GATES = {"G0_scope", "G1_tests", "G2_accuracy", "G3_performance", "G4_reproducibility",
         "G5_review", "G6_merge"}

def load(src: "str | Path") -> dict:
    """Parse JSON from a path or ``git show`` output; {} when unusable."""
    try:
        return json.loads(src.read_text() if isinstance(src, Path) else src)
    except (json.JSONDecodeError, OSError):
        return {}

def git(root: Path, *args: str) -> tuple[int, str]:
    proc = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    return proc.returncode, proc.stdout.strip()

def main() -> int:
    ap = argparse.ArgumentParser(description="assert the publish actually landed")
    ap.add_argument("--run-id", default="")
    ap.add_argument("--ref", default="origin/prerelease")
    ap.add_argument("--root", default=str(Path(__file__).resolve().parent.parent))
    args = ap.parse_args()
    root = Path(args.root).resolve()
    ledger, versions = root / "benchmarks/ledger", root / "benchmarks/results/versions"
    entries = {p.stem: load(p) for p in sorted(ledger.glob("*.json"))}
    run_id = args.run_id or max(entries, key=lambda k: entries[k].get("created_at") or "", default="")
    e = entries.get(run_id) or {}
    g = e.get("gates") if isinstance(e.get("gates"), dict) else {}
    dirs = len(list(versions.glob("v*/manifest.json")))
    accepted = sum(1 for x in entries.values()
                   if x.get("decision") == "accepted" and x.get("perf_index") is not None)
    printed = (load(root / "benchmarks/results/dashboard/dashboard.json").get("summary") or {}).get("accepted")
    code, tree = git(root, "ls-tree", "--name-only", args.ref, "benchmarks/ledger/")
    remote = (load(git(root, "show", f"{args.ref}:benchmarks/results/dashboard/dashboard.json")[1])
              .get("summary") or {}).get("accepted")
    ahead = int(git(root, "rev-list", "--count", f"origin/main..{args.ref}")[1] or 0)
    checks = [
        (bool(entries), "benchmarks/ledger is empty"),
        (bool(e), f"benchmarks/ledger/{run_id}.json missing or unparseable"),
        (e.get("schema_version") == 1, f"{run_id}: schema_version != 1"),
        (e.get("run_id") == run_id, f"{run_id}: run_id != file name"),
        (e.get("decision") in DECISIONS, f"{run_id}: decision outside enum"),
        (not (GATES - set(g)), f"{run_id}: gates missing {sorted(GATES - set(g))}"),
        (isinstance(e.get("accuracy"), dict), f"{run_id}: accuracy block missing"),
        (printed == dirs, f"dashboard accepted={printed} != {dirs} versions/v*/ dirs"),
        (printed == accepted, f"dashboard accepted={printed} != {accepted} accepted ledger cycles"),
        (code == 0, f"cannot read {args.ref} (git fetch first)"),
        (f"benchmarks/ledger/{run_id}.json" in tree.splitlines(),
         f"{args.ref} lacks benchmarks/ledger/{run_id}.json -- publish push not landed yet?"),
        (remote == printed, f"{args.ref} dashboard accepted={remote} is stale vs local {printed}"),
    ]
    bad = [msg for ok, msg in checks if not ok]
    report = {"ok": not bad, "run_id": run_id,
              "branch": git(root, "rev-parse", "--abbrev-ref", "HEAD")[1],
              "ledger_cycles": len(entries), "accepted": accepted, "versions": dirs,
              "dashboard_accepted": printed, "ahead_of_main": ahead, "problems": bad}
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0 if not bad else 1

if __name__ == "__main__":
    raise SystemExit(main())
