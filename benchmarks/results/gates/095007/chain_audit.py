"""Does the accepted chain still describe the shipped code?

`versions/index.json` says v001..v011 with a cumulative perf_index.  Each version
came from one accepted ledger row, i.e. one merged cycle.  Two questions nobody
has asked of that chain:

  1. is each accepted patch still present in HEAD (or was it later reverted /
     superseded by a follow-up cycle)?
  2. was any accepted row later contradicted by a *paired* measurement of the
     same variable -- e.g. the thread-widen family, where `cd#16` measured the
     same lever at 0.9206 in-situ after it had been accepted?

Read-only: `git` plumbing + benchmarks/results/versions/index.json + ledger rows.
Writes only its own JSON.
"""

import json
import os
import subprocess

REPO = "/data/home/lucasbai/code/mini-vllm"
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "chain_audit.json")
INDEX = os.path.join(REPO, "benchmarks/results/versions/index.json")
CODE_PREFIXES = ("mini_vllm/", "benchmarks/bench_gate.py", "scripts/run_gate.py")


def git(*args, check=True):
    p = subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True)
    if check and p.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {p.stderr.strip()}")
    return p.stdout.strip()


def main():
    idx = json.load(open(INDEX))
    out = {"n_versions": idx["count"], "latest": idx["latest"], "versions": []}
    for v in idx["versions"]:
        sha = git("rev-parse", "--verify", v["candidate_sha"] + "^{commit}", check=False)
        rec = {"version": v["version"], "run_id": v["run_id"], "candidate_sha": v["candidate_sha"],
               "resolved": sha or None, "perf_index": v.get("perf_index"),
               "cumulative": v.get("cumulative"), "proposal_id": v.get("proposal_id")}
        if not sha:
            rec["status"] = "candidate commit not found in this clone"
            out["versions"].append(rec)
            continue
        # find the merge commit that landed it (subject grep), else use the sha itself
        merges = git("log", "--merges", "--format=%H", "--grep", v["run_id"],
                     "prerelease", check=False).split()
        rec["merge"] = merges[0] if merges else None
        base = (merges[0] + "^1") if merges else (sha + "^")
        files = git("diff", "--name-only", base, sha, "--", *CODE_PREFIXES, check=False).split()
        rec["code_files"] = files
        patch = git("diff", base, sha, "--", *CODE_PREFIXES, check=False)
        rec["code_patch_bytes"] = len(patch)
        if not files:
            rec["status"] = "no code change in this cycle (instrumentation/evidence only)"
            out["versions"].append(rec)
            continue
        # reverse-apply against HEAD: if it applies, the patch is gone from today's tree
        p = subprocess.run(["git", "apply", "-R", "--check", "--3way"], cwd=REPO,
                           input=patch, capture_output=True, text=True)
        rec["revert_check"] = ("patch no longer present in HEAD" if p.returncode == 0
                               else "patch (at least partly) still present")
        rec["revert_stderr"] = (p.stderr.strip().splitlines()[:2] if p.returncode == 0 else None)
        # forward-apply against HEAD: if it applies, the patch was never landed there at all
        f = subprocess.run(["git", "apply", "--check"], cwd=REPO, input=patch,
                           capture_output=True, text=True)
        rec["forward_check"] = ("patch would apply cleanly to HEAD (i.e. NOT in the tree)"
                                if f.returncode == 0 else "forward apply conflicts (overlaps HEAD)")
        out["versions"].append(rec)
        print(f"{rec['version']} {rec['run_id']:10s} pi={rec['perf_index']:.4f} "
              f"files={len(files)} {rec['revert_check']}")

    # how many versions carry any code at all
    code = [r for r in out["versions"] if r.get("code_files")]
    out["n_with_code"] = len(code)
    out["n_instrumentation_only"] = len(out["versions"]) - len(code)
    out["n_patch_gone"] = sum(1 for r in code if r.get("revert_check", "").startswith("patch no longer"))
    out["n_patch_present"] = sum(1 for r in code if r.get("revert_check", "").startswith("patch (at least"))
    print(f"\nversions={out['n_versions']} with_code={out['n_with_code']} "
          f"instrumentation_only={out['n_instrumentation_only']} "
          f"gone_from_HEAD={out['n_patch_gone']} still_present={out['n_patch_present']}")
    json.dump(out, open(OUT, "w"), ensure_ascii=False, indent=1)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
