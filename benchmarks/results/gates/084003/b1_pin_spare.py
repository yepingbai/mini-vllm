"""081007 left the ~10% b1 step at t~22 s unexplained.  Two cheap hypotheses are
distinguishable from /proc alone:

  H1 scheduler placement -- after ~20 s of sustained 8-thread load the kernel's
     load balancer migrates our threads (different core / LLC / CCD), which would
     tax every tiny op (the ~5 us/op "environment tax" of BC1-E1) and hit b1 far
     harder than the GEMM-dominated b8;
  H2 engine-internal state -- KV pool / allocator growth inside this engine.

This probe runs 20 back-to-back b1 windows and records, per window, the CPU each
thread of the process was last seen on (thread -> processor from /proc), so the
step can be aligned against placement changes.  Run with --pin to repeat the same
series under a fixed 8-CPU affinity: if the step is H1, pinning should remove it.
"""
import argparse, json, os, statistics, sys, time
os.environ["OMP_NUM_THREADS"] = "8"; os.environ["MKL_NUM_THREADS"] = "8"
sys.path.insert(0, os.getcwd())
import torch
torch.set_num_threads(8); torch.set_num_interop_threads(1); torch.set_grad_enabled(False)
real_argv = sys.argv[1:]
sys.argv = [sys.argv[0], "--out", "/tmp/bg_082007", "--model", "/data/home/lucasbai/models/Qwen3-0.6B"]
from benchmarks.bench_gate import run_case  # noqa: E402
sys.argv = [sys.argv[0]] + real_argv
from mini_vllm import LLMEngine

ap = argparse.ArgumentParser()
ap.add_argument("--cpus", default="")   # e.g. "0,2,4,6,8,10,12,14": one logical per physical core
ap.add_argument("--windows", type=int, default=12)
ap.add_argument("--out", required=True)
ap.add_argument("--threads", type=int, default=8)
a = ap.parse_args()

pin_set = [int(x) for x in a.cpus.split(",") if x.strip()]
if pin_set:
    os.sched_setaffinity(0, set(pin_set))
cpu_affinity = sorted(os.sched_getaffinity(0))

def placement():
    """thread id -> last processor, plus the multiset summary."""
    out = {}
    for tid in os.listdir("/proc/self/task"):
        try:
            with open(f"/proc/self/task/{tid}/stat") as fh:
                fields = fh.read().rsplit(") ", 1)[1].split()
            out[tid] = int(fields[36])   # field 39 overall = processor
        except Exception:
            continue
    return out

g = json.load(open("benchmarks/golden/golden.json"))
prompt = [list(g["per_cases"]["decode_b1"]["prompt_token_ids"])] if "per_cases" in g else [
    list(g["perf_cases"]["decode_b1"]["prompt_token_ids"])]
eng = LLMEngine("/data/home/lucasbai/models/Qwen3-0.6B", trace=lambda r: None, device="cpu", dtype="float32",
                max_model_len=2048, max_num_seqs=16, max_num_batched_tokens=2048, kvcache_block_size=32,
                num_kvcache_blocks=256, enforce_eager=True, enable_prefix_caching=False)
run_case(eng, prompt, 16)   # warm-up, same as 081007

rows, t0 = [], time.perf_counter()
prev = placement()
for i in range(a.windows):
    r = run_case(eng, prompt, 16)
    cur = placement()
    moved = [tid for tid in cur if tid in prev and cur[tid] != prev[tid]]
    rows.append({"i": i, "t_s": round(time.perf_counter() - t0, 3),
                 "decode_tok_s": round(r["decode_tok_s"], 4),
                 "threads_seen": len(cur),
                 "n_threads_moved_since_last": len(moved),
                 "distinct_cpus": sorted({int(v) for v in cur.values()}),
                 "placement": cur,
                 "pinned": bool(pin_set)})
    prev = cur

vals = [r["decode_tok_s"] for r in rows]
def step_at(v):
    drops = [(100.0 * (v[i+1] - v[i]) / v[i], i) for i in range(len(v) - 1)]
    return min(drops)   # (pct, index of the last pre-step window)
pct, idx = step_at(vals)
pre, post = vals[:idx+1], vals[idx+1:]
res = {"pinned": bool(pin_set), "pin_set": pin_set, "affinity": cpu_affinity, "threads": a.threads, "windows": a.windows,
       "rows": rows, "values": vals,
       "step": {"largest_pct": round(pct, 2), "index": idx, "at_t_s": rows[idx+1]["t_s"],
                "pre_mean": round(statistics.fmean(pre), 4), "post_mean": round(statistics.fmean(post), 4),
                "pre_sd_pct": round(100*statistics.pstdev(pre)/statistics.fmean(pre), 2),
                "post_sd_pct": round(100*statistics.pstdev(post)/statistics.fmean(post), 2),
                "change_pct": round(100*(statistics.fmean(post)-statistics.fmean(pre))/statistics.fmean(pre), 2)},
       "first_half_sd_pct": round(100*statistics.pstdev(vals[:len(vals)//2])/statistics.fmean(vals[:len(vals)//2]), 2),
       "all_sd_pct": round(100*statistics.pstdev(vals)/statistics.fmean(vals), 2),
       "placement_changes_at": [r["i"] for r in rows if r["n_threads_moved_since_last"] > 0],
       "distinct_cpu_sets": sorted({tuple(r["distinct_cpus"]) for r in rows})}
os.makedirs("benchmarks/results/gates/084003", exist_ok=True)
tag = "pinned" if pin_set else "unpinned"
json.dump(res, open(f"benchmarks/results/gates/084003/b1_step_placement_{tag}.json", "w"), indent=2)
print(f"[{tag}] step {res['step']['largest_pct']}% at i={idx} t={res['step']['at_t_s']}s "
      f"pre={res['step']['pre_mean']} post={res['step']['post_mean']} change={res['step']['change_pct']}%")
print(f"[{tag}] sd all={res['all_sd_pct']}% first_half={res['first_half_sd_pct']}% "
      f"placement_changes_at={res['placement_changes_at']} distinct_sets={len(res['distinct_cpu_sets'])}")
print(f"[{tag}] affinity={cpu_affinity}")
