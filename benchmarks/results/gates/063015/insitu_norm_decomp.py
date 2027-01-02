"""What makes the in-situ RMSNorm call 40us when the same math is 2.6us isolated?"""
import json, os, sys, time
os.environ["OMP_NUM_THREADS"] = "8"; os.environ["MKL_NUM_THREADS"] = "8"
sys.path.insert(0, os.getcwd())
import torch
torch.set_num_threads(8); torch.set_num_interop_threads(1); torch.set_grad_enabled(False)
import mini_vllm.layers.layernorm as LN
import mini_vllm.engine.model_runner as MR
from mini_vllm import LLMEngine, SamplingParams

state = {"decode": False}; rec = []
_orig = LN.RMSNorm.forward
def wrapped(self, x, residual=None):
    if not state["decode"]:
        return _orig(self, x, residual)
    t0 = time.perf_counter()
    tmp = torch.empty_like(x); del tmp
    t1 = time.perf_counter()
    y = x * 2.0; del y
    t2 = time.perf_counter()
    r = _orig(self, x, residual)
    t3 = time.perf_counter()
    rec.append(((t1 - t0) * 1e6, (t2 - t1) * 1e6, (t3 - t2) * 1e6, tuple(x.shape)))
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
def st(v):
    v = sorted(v); n = len(v)
    return {"n": n, "median": round(v[n // 2], 1), "p10": round(v[n // 10], 1), "p90": round(v[int(n * .9)], 1)}
out = {
 "empty_like_us": st([r[0] for r in rec]),
 "mul_us": st([r[1] for r in rec]),
 "norm_forward_us": st([r[2] for r in rec]),
 "shapes": sorted({str(r[3]) for r in rec}),
 "calls_per_step": round(len(rec) / len([r for r in rows if not r["is_prefill"]]), 1),
}
print(json.dumps(out, indent=1))
json.dump(out, open("benchmarks/results/gates/063015/insitu_norm_decomp.json", "w"), indent=1)
