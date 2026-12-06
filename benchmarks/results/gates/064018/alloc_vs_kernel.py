"""In-situ small-op cost: allocation or kernel?  in-place (no alloc) vs out-of-place, same probe."""
import json, os, sys, time
os.environ["OMP_NUM_THREADS"] = "8"; os.environ["MKL_NUM_THREADS"] = "8"
sys.path.insert(0, os.getcwd())
import torch
torch.set_num_threads(8); torch.set_num_interop_threads(1); torch.set_grad_enabled(False)
import mini_vllm.layers.layernorm as LN
import mini_vllm.engine.model_runner as MR
from mini_vllm import LLMEngine, SamplingParams

def bench_iso(fn, n=2000):
    for _ in range(50): fn()
    t0 = time.perf_counter()
    for _ in range(n): fn()
    return (time.perf_counter() - t0) / n * 1e6

x1 = torch.randn(1, 1024); x2 = torch.randn(8, 1024)
iso = {
 "empty_like_1x1024_us": round(bench_iso(lambda: torch.empty_like(x1)), 2),
 "empty_like_8x1024_us": round(bench_iso(lambda: torch.empty_like(x2)), 2),
 "mul_out_of_place_us": round(bench_iso(lambda: x1 * x1), 2),
 "mul_inplace_us": round(bench_iso(lambda: x1.mul_(1.0)), 2),
}
state = {"decode": False}; rec = []
_orig = LN.RMSNorm.forward
def wrapped(self, x, residual=None):
    if not state["decode"]:
        return _orig(self, x, residual)
    t0 = time.perf_counter(); e = torch.empty_like(x); del e; t1 = time.perf_counter()
    t2 = time.perf_counter(); x.mul_(1.0); t3 = time.perf_counter()
    y = x * 1.0; del y; t4 = time.perf_counter()
    r = _orig(self, x, residual); t5 = time.perf_counter()
    rec.append(((t1-t0)*1e6, (t3-t2)*1e6, (t4-t3)*1e6, (t5-t4)*1e6))
    return r
LN.RMSNorm.forward = wrapped
run = MR.ModelRunner.run
def _run(self, seqs, is_prefill):
    state["decode"] = not is_prefill
    return run(self, seqs, is_prefill)
MR.ModelRunner.run = _run
rows = []
g = json.load(open("benchmarks/golden/golden.json"))
eng = LLMEngine("/data/home/lucasbai/models/Qwen3-0.6B", trace=rows.append, device="cpu", dtype="float32",
                max_model_len=2048, max_num_seqs=16, max_num_batched_tokens=2048, kvcache_block_size=32,
                num_kvcache_blocks=256, enforce_eager=True, enable_prefix_caching=False)
eng.add_request(list(g["perf_cases"]["decode_b1"]["prompt_token_ids"]),
                SamplingParams(temperature=0.0, max_tokens=16, ignore_eos=True))
while not eng.is_finished(): eng.step()
def med(v):
    v = sorted(v); return round(v[len(v)//2], 2)
insitu = {
 "empty_like_us": med([r[0] for r in rec]),
 "mul_inplace_us": med([r[1] for r in rec]),
 "mul_alloc_us": med([r[2] for r in rec]),
 "norm_forward_us": med([r[3] for r in rec]),
 "calls_per_step": round(len(rec) / len([r for r in rows if not r["is_prefill"]]), 1),
}
out = {"isolated": iso, "in_situ": insitu,
       "derived": {
        "alloc_cost_in_situ_us": round(insitu["empty_like_us"] - iso["empty_like_1x1024_us"], 2),
        "kernel_cost_in_situ_us": round(insitu["mul_inplace_us"] - iso["mul_inplace_us"], 2),
        "alloc_share_of_norm_pct": round((insitu["empty_like_us"] - iso["empty_like_1x1024_us"])
                                         / insitu["norm_forward_us"] * 100, 1)}}
print(json.dumps(out, indent=1))
json.dump(out, open("benchmarks/results/gates/064018/alloc_vs_kernel.json", "w"), indent=1)
