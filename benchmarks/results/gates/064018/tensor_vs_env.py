"""Is the in-situ small-op penalty in the tensor (layout/dtype) or in the environment?
Capture the real decode tensors, then replay the same op on them after the engine stops."""
import json, os, sys, time
os.environ["OMP_NUM_THREADS"] = "8"; os.environ["MKL_NUM_THREADS"] = "8"
sys.path.insert(0, os.getcwd())
import torch
torch.set_num_threads(8); torch.set_num_interop_threads(1); torch.set_grad_enabled(False)
import mini_vllm.layers.layernorm as LN
import mini_vllm.engine.model_runner as MR
from mini_vllm import LLMEngine, SamplingParams

state = {"decode": False}; cap = []; live = []
_orig = LN.RMSNorm.forward
def wrapped(self, x, residual=None):
    if state["decode"]:
        t0 = time.perf_counter(); x.mul_(1.0); t1 = time.perf_counter()
        y = x * 1.0; t2 = time.perf_counter()
        if len(cap) < 40:
            cap.append({"mul_inplace_us": (t1-t0)*1e6, "mul_alloc_us": (t2-t1)*1e6,
                        "shape": list(x.shape), "stride": list(x.stride()), "dtype": str(x.dtype),
                        "contig": x.is_contiguous(), "ptr_aligned": x.data_ptr() % 64 == 0})
            live.append(x)   # keep the exact tensor alive for the replay
        del y
    return _orig(self, x, residual)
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

def bench(fn, n=2000):
    for _ in range(50): fn()
    t0 = time.perf_counter()
    for _ in range(n): fn()
    return (time.perf_counter() - t0) / n * 1e6

def med(v):
    v = sorted(v); return round(v[len(v)//2], 2)
res = {"captured": len(cap),
       "shapes": sorted({str(c["shape"]) for c in cap}),
       "strides": sorted({str(c["stride"]) for c in cap}),
       "all_contiguous": all(c["contig"] for c in cap),
       "in_situ": {"mul_inplace_us": med([c["mul_inplace_us"] for c in cap]),
                   "mul_alloc_us": med([c["mul_alloc_us"] for c in cap])}}
# replay on the exact captured tensors, and on fresh same-shape tensors
t = live[0]
res["replay_captured_tensor"] = {"shape": list(t.shape), "stride": list(t.stride())}
with torch.inference_mode():
    res["replay_captured_tensor"]["mul_inplace_us"] = round(bench(lambda: t.mul_(1.0)), 2)
    res["replay_captured_tensor"]["mul_alloc_us"] = round(bench(lambda: t * 1.0), 2)
f = torch.randn(*t.shape)
with torch.inference_mode():
    g_ = torch.randn(*t.shape)
    res["replay_fresh_tensor_inference_mode"] = {
        "mul_inplace_us": round(bench(lambda: g_.mul_(1.0)), 2),
        "mul_alloc_us": round(bench(lambda: g_ * 1.0), 2)}
res["replay_fresh_tensor_normal_mode"] = {
    "mul_inplace_us": round(bench(lambda: f.mul_(1.0)), 2),
    "mul_alloc_us": round(bench(lambda: f * 1.0), 2)}
print(json.dumps(res, indent=1))
json.dump(res, open("benchmarks/results/gates/064018/tensor_vs_env.json", "w"), indent=1)
