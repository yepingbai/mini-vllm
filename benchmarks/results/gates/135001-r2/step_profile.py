"""Where does the real b8 decode step spend its time, and how much of it is avoidable?

The allocator / pinning / wait-policy / gc doors all closed on the *environment*, and the
affinity work closed the *scheduler*.  What is left is the step's own op mix: a 0.6B fp32
model has to stream 2.4 GB of weights per step, so the interesting number is how much of the
step time is NOT weight-streaming.  This probe profiles the shipped decode_b8 case with
torch.profiler and reports

  * the top ops by self CPU time (share of the profiled window)
  * the same split by module (linear / attention / norm / rope / embed_head / sampler)
  * the implied weight-bandwidth, so the profile can be read against the measured ceiling

Read-only: it imports the shipped engine, changes no file under mini_vllm/ and never touches
the gate's timing path.
"""
import json, os, sys, time
os.environ["OMP_NUM_THREADS"] = "8"; os.environ["MKL_NUM_THREADS"] = "8"
sys.path.insert(0, os.getcwd())
import torch
torch.set_num_threads(8); torch.set_num_interop_threads(1); torch.set_grad_enabled(False)
sys.argv = [sys.argv[0], "--out", "/tmp/bench_gate_probe_135001r2", "--model", "/data/home/lucasbai/models/Qwen3-0.6B"]
from benchmarks.bench_gate import run_case  # noqa: E402
from mini_vllm import LLMEngine  # noqa: E402
from torch.profiler import profile, ProfilerActivity  # noqa: E402

g = json.load(open("benchmarks/golden/golden.json"))
pc = g["perf_cases"]
prompts = {"decode_b8": [list(p) for p in pc["decode_b8"]["prompt_token_ids"]],
           "prefill_512": [list(pc["prefill_512"]["prompt_token_ids"])]}
max_tokens = {"decode_b8": 16, "prefill_512": 1}

eng = LLMEngine("/data/home/lucasbai/models/Qwen3-0.6B", trace=lambda r: None, device="cpu", dtype="float32",
                max_model_len=2048, max_num_seqs=16, max_num_batched_tokens=2048, kvcache_block_size=32,
                num_kvcache_blocks=256, enforce_eager=True, enable_prefix_caching=False)
for c in prompts:
    run_case(eng, prompts[c], max_tokens[c])

res = {}
for case in ("decode_b8", "prefill_512"):
    t0 = time.perf_counter()
    run_case(eng, prompts[case], max_tokens[case])
    wall = time.perf_counter() - t0
    with profile(activities=[ProfilerActivity.CPU], record_shapes=False) as prof:
        run_case(eng, prompts[case], max_tokens[case])
    ev = prof.key_averages()
    rows = []
    for e in ev:
        if e.self_device_time_total or e.self_cpu_time_total <= 0:
            pass
        rows.append({"name": e.key, "self_cpu_us": e.self_cpu_time_total,
                     "calls": e.count})
    rows.sort(key=lambda r: -r["self_cpu_us"])
    total = sum(r["self_cpu_us"] for r in rows) or 1.0
    top = [{"name": r["name"][:110], "share": round(r["self_cpu_us"] / total, 4),
            "self_ms": round(r["self_cpu_us"] / 1000.0, 2), "calls": r["calls"]}
           for r in rows[:18]]
    groups = {"linear": 0.0, "attention": 0.0, "norm": 0.0, "rope": 0.0,
              "embed_head": 0.0, "sampler": 0.0, "other": 0.0}
    for r in rows:
        n = r["name"].lower()
        if "linear" in n or "addmm" in n or "mm" == n or n.startswith("aten::linear") or "gemm" in n:
            groups["linear"] += r["self_cpu_us"]
        elif "attention" in n or "softmax" in n or "bmm" in n or "scaled_dot" in n or "flash" in n:
            groups["attention"] += r["self_cpu_us"]
        elif "norm" in n or "layer_norm" in n or "rms" in n:
            groups["norm"] += r["self_cpu_us"]
        elif "rope" in n or "rotary" in n:
            groups["rope"] += r["self_cpu_us"]
        elif "embed" in n or "logits" in n or "vocab" in n:
            groups["embed_head"] += r["self_cpu_us"]
        elif "sampl" in n or "argmax" in n or "multinomial" in n:
            groups["sampler"] += r["self_cpu_us"]
        else:
            groups["other"] += r["self_cpu_us"]
    res[case] = {"wall_s": round(wall, 3), "profiled_total_ms": round(total / 1000.0, 2),
                 "top_ops": top,
                 "module_share": {k: round(v / total, 4) for k, v in groups.items()}}
    print(case, "wall", round(wall, 3), "s; module share",
          {k: round(v / total, 3) for k, v in groups.items()})

# implied bandwidth on the decode case: 0.6B params in fp32 + one LM head read per step
params_bytes = 0.6e9 * 4
d = res["decode_b8"]
steps = 2  # 16 tokens at b8 = 2 steps; prefill is 1 step
res["implied_decode_bw_gbs"] = {
    "assumption": "b8 decode = 2 steps for 16 tokens; each step streams the full fp32 weight set",
    "gb_per_step": round(params_bytes / 1e9, 3),
    "step_ms_if_all_wall_is_weight_streaming": round(d["wall_s"] * 1000 / steps, 1),
    "bw_gbs": round(params_bytes * steps / d["wall_s"] / 1e9, 1),
}
path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "step_profile.json")
json.dump(res, open(path, "w"), indent=1)
print(json.dumps(res["implied_decode_bw_gbs"], indent=1))
print("wrote", path)
