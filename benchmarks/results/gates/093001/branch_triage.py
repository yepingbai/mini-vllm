"""Read-only triage of the unmerged cycle branches: which carry code, what
lever each one implements, and whether that lever is already a registered dead
route in docs/CLOSED_DOORS.md.

Motivation: 090007 showed 83 of 355 cycle branches still carry a patch that is
not in `prerelease`.  The contract forbids deleting them, so the only way to
shrink that pile is for a human to see, per branch, *what lever it was* and
*whether that lever is already closed*.  This script produces that table; it
writes only its own JSON.

Classification is deliberately mechanical: a branch is reduced to the set of
(file, enclosing-def) pairs its diff touches, branches sharing that signature
are one cluster, and each cluster gets `registered` = True only when its
signature or commit subjects match a keyword from the dead-route registry below
(hand-mapped from docs/CLOSED_DOORS.md, rows 1-16 + the BC1-E* register).  Any
cluster that does not match is an *unregistered* lever: a possible retest.

Read-only: `git` plumbing + benchmarks/ledger/*.json.
"""

import json
import os
import re
import subprocess
from collections import Counter, defaultdict

REPO = "/data/home/lucasbai/code/mini-vllm"
BASE = "prerelease"
LEDGER = os.path.join(REPO, "benchmarks", "ledger")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "branch_triage.json")

CODE_PREFIXES = ("mini_vllm/", "benchmarks/bench_gate.py", "scripts/run_gate.py")

# (regex over "<file>:<def>|<subject>|added lines", door id, why)
DEAD_ROUTES = [
    (r"(?i)(mirror|attention_kv|kv_mirror)", "cd#1", "dense KV mirror: 1.0278 in-situ"),
    (r"(?i)(paged|gather|zero.?copy)", "cd#2", "paged gather: 0.78-0.83x"),
    (r"(?i)(panel|p8|p32|onednn|transpose|w@x)", "cd#3", "linear panel/oneDNN: +-3%"),
    (r"(?i)(packed|pack_weights|resident)", "cd#4", "resident packed weights: 1.025*"),
    (r"(?i)(head_panel|head.panel|rows.?==.?1)", "cd#5", "b1 head panel: 1.0085-1.0147"),
    (r"(?i)(body.?panel|16.?panel|24.?panel|32.?panel)", "cd#6", "b1 body panel: saturated at 8"),
    (r"(?i)(rms_?norm|rmsnorm|layernorm)", "cd#15", "b1 small-op rewrites: 1.003-1.0277*"),
    (r"(?i)(rope)", "cd#15", "b1 small-op rewrites: 1.003-1.0277*"),
    (r"(?i)(dispatch|merge_?qk|qk_?merge|fuse)", "cd#14", "decode dispatch merge: 1.017-1.03066* raw"),
    (r"(?i)(thp|huge.?page|madvise|mtransparent)", "cd#9", "THP: 1.0177 raw / 1.0103 de-biased"),
    (r"(?i)(threads|n_threads|thread_count|num_threads|set_num_threads|affinity|taskset|omp)", "cd#16", "thread wiring: 0.9206 in-situ"),
    (r"(?i)(compile|torch\.compile|dynamo|graph)", "cd#10", "torch.compile: 1.006-1.009"),
    (r"(?i)(sampl|argmax|postprocess|schedule|alloc|malloc|cache.?alloc|numa)", "cd#11", "host tail: 1.0081*"),
    (r"(?i)(attn|sdpa|flash|causal|mask)", "cd#12/#13", "prefill non-GEMM / key_mask: 1.0280* / 0 ms"),
    (r"(?i)(index_copy|kv_store|kv_copy|copy_into)", "cd#8", "b1 attention/KV copy: <=2.6%"),
    (r"(?i)(bf16|fp16|quant|int8|fp8|low.?precision)", "prec", "rejected by RELEASE_STANDARD 3.3"),
]



BOOKKEEPING = re.compile(r"^(bench\b|bench\(|cycle \d|evidence\(|chore\(|publish|api-\d+: gate)")
FIX_WORDS = re.compile(r"(?i)(must |should |leak|straddle|clamp|wrong|incorrect|bug|honour|honor|"
                       r"guard|refus|cancel|hang|eos|integrality|over-budget|headroom|probe)")
API_FILES = ("mini_vllm/server/",)


def classify(subjects, sig):
    """What was this branch *about*: a perf lever, a correctness/API fix, or
    bookkeeping?  Bookkeeping commits are skipped; the first remaining subject
    wins, and a server-path diff or an `api-` subject overrides to `api`."""
    code_subjects = [s for s in subjects if not BOOKKEEPING.match(s.strip())]
    files = {f for f, _ in sig}
    if any(f.startswith(API_FILES) for f in files):
        return "api", (code_subjects[0] if code_subjects else subjects[0] if subjects else "-")
    if not code_subjects:
        return "evidence", "-"
    head = code_subjects[-1] if len(code_subjects) > 1 else code_subjects[0]
    if re.match(r"(?i)^(fix|api)[\(:]", head.strip()) or FIX_WORDS.search(head):
        return "fix", head
    return "perf", head

def git(*args, check=True):
    p = subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True)
    if check and p.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {p.stderr.strip()}")
    return p.stdout


def ledgers():
    led = {}
    for name in os.listdir(LEDGER):
        if not name.endswith(".json"):
            continue
        try:
            d = json.load(open(os.path.join(LEDGER, name)))
        except Exception:
            continue
        led[name[:-5]] = d
    return led


DEF_RE = re.compile(r"^\s*(?:async\s+)?(?:def|class)\s+([A-Za-z_][A-Za-z0-9_]*)")
HUNK_RE = re.compile(r"^@@ [^@]*@@ ?(.*)$")


def diff_signature(branch):
    """(file, enclosing def) pairs touched by this branch's code diff."""
    diff = git("diff", "-U0", f"{BASE}...{branch}", "--", *CODE_PREFIXES)
    sig, cur_file = set(), None
    for line in diff.splitlines():
        if line.startswith("+++ b/"):
            cur_file = line[6:]
            continue
        if line.startswith("@@ "):
            m = HUNK_RE.match(line)
            ctx = (m.group(1).strip() if m else "")
            d = DEF_RE.match(ctx)
            sig.add((cur_file, d.group(1) if d else (ctx[:40] or "-")))
    return diff, sig


def main():
    led = ledgers()
    branches = git("for-each-ref", "--format=%(refname:short)",
                   "refs/heads/bench-dev-improved-*").split()
    records = []
    for b in branches:
        unlanded = [l for l in git("cherry", BASE, b).splitlines() if l.startswith("+")]
        if not unlanded:
            continue
        diff, sig = diff_signature(b)
        if not sig:            # code prefix touched but no hunks (pure rename/etc.)
            continue
        subjects = git("log", "--format=%s", f"{BASE}..{b}").splitlines()
        rid = b.rsplit("-", 2)[-2] if b.count("-") >= 2 else b
        row = led.get(rid) or {}
        added = [l[1:] for l in diff.splitlines() if l.startswith("+") and not l.startswith("+++")]
        blob = " ".join([f"{f}:{d}" for f, d in sorted(sig)] + subjects + added[:80])
        kind, lever = classify(subjects, sig)
        door = [{"door": k, "why": why} for rx, k, why in DEAD_ROUTES if re.search(rx, blob)]
        records.append({
            "branch": b,
            "kind": kind,
            "lever": lever,
            "run_id": rid,
            "tip": git("rev-parse", "--short", b).strip(),
            "unlanded_commits": len(unlanded),
            "subjects": subjects[:4],
            "files": sorted({f for f, _ in sig}),
            "signature": sorted(f"{f}:{d}" for f, d in sig),
            "added_lines": len(added),
            "ledger_decision": row.get("decision"),
            "ledger_pi": row.get("perf_index"),
            "ledger_kind": row.get("kind"),
            "doors": door,
        })

    clusters = defaultdict(list)
    for r in records:
        clusters[tuple(r["signature"])].append(r)
    cl = []
    for sig, members in sorted(clusters.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        doors = Counter(d["door"] for m in members for d in m["doors"])
        cl.append({
            "files": sorted({str(k).split(":", 1)[0] for k in sig}),
            "signature": list(sig),
            "n_branches": len(members),
            "branches": [m["branch"] for m in members],
            "run_ids": [m["run_id"] for m in members],
            "subjects": sorted({s for m in members for s in m["subjects"]})[:6],
            "doors": dict(doors),
            "registered": bool(doors),
            "unregistered_reason": None if doors else
                "no CLOSED_DOORS keyword matches this signature or its commit subjects",
        })
    out = {
        "base": BASE,
        "n_branches": len(branches),
        "n_with_unlanded_code": len(records),
        "n_clusters": len(cl),
        "n_registered_clusters": sum(1 for c in cl if c["registered"]),
        "n_unregistered_clusters": sum(1 for c in cl if not c["registered"]),
        "n_in_unregistered_branches": sum(c["n_branches"] for c in cl if not c["registered"]),
        "kind_counts": dict(Counter(r["kind"] for r in records)),
        "gate_counts": dict(Counter(r["ledger_kind"] for r in records)),
        "decision_counts": dict(Counter(r["ledger_decision"] for r in records)),
        "clusters": cl,
        "branches": records,
    }
    json.dump(out, open(OUT, "w"), ensure_ascii=False, indent=1)
    print(f"branches={len(branches)} with_code={len(records)} clusters={len(cl)} "
          f"registered={out['n_registered_clusters']} unregistered={out['n_unregistered_clusters']} "
          f"({out['n_in_unregistered_branches']} branches)")
    for c in cl[:14]:
        d = ",".join(c["doors"]) or "UNREGISTERED"
        print(f"  n={c['n_branches']:2d} {c['files'][:2]} :: {c['signature'][0] if c['signature'] else '-'} [{d}]")


if __name__ == "__main__":
    main()
