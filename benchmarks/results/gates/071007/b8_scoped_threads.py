"""In-situ, same-process interleaved A/B: 16 threads scoped to the GEMM calls only.

045010 widened threads *globally* for decode and lost 1.2% (b8 78.13 vs 79.06 tok/s), while
b8_gemm_ceiling.json shows the shipped panel kernel is 1.28-1.76x faster at 16 threads when it
is allowed to use them.  The untested cell is therefore the *scoping*: keep 8 threads for the
113 RMSNorms / 28 Rotaries / attention / sampler (29.7 ms of the step) and give the GEMMs 16.
This monkeypatches the real linear entry points (no source edit) and measures tok/s and step_ms.
"""
import json, os, sys, time
os.environ["OMP_NUM_THREADS"] = "16"; os.environ["MKL_NUM_THREADS"] = "16"
sys.path.insert(0, os.getcwd())
import torch
torch.set_num_threads(8); torch.set_num_interop_threads(1); torch.set_grad_enabled(False)
import mini_vllm.layers.linear as LIN
import mini_vllm.layers.embed_head as EH
from mini_vllm import LLMEngine, SamplingParams

MODE = {"on": False}
GEMM_THREADS = 16
_ship = LIN._linear
def scoped(x, w, *a, **kw):
    if not MODE["on"]:
        return _ship(x, w, *a, **kw)
    torch.set_num_threads(GEMM_THREADS)
    try:
        return _ship(x, w, *a, **kw)
    finally:
        torch.set_num_threads(8)
LIN._linear = scoped
EH._linear = scoped      # embed_head imports the name directly
g = json.load(open("benchmarks/golden/golden.json"))
prompts = [list(x) for x in g["perf_cases"]["decode_b8"]["prompt_token_ids"]]

def arm(on):
    MODE["on"] = on
    torch.set_num_threads(8)
    rows = []
    eng = LLMEngine("/data/home/lucasbai/models/Qwen3-0.6B", trace=rows.append, device="cpu", dtype="float32",
                    max_model_len=2048, max_num_seqs=16, max_num_batched_tokens=2048, kvcache_block_size=32,
                    num_kvcache_blocks=256, enforce_eager=True, enable_prefix_caching=False)
    for pr in prompts:
        eng.add_request(pr, SamplingParams(temperature=0.0, max_tokens=32, ignore_eos=True))
    n = 0
    while not eng.is_finished():
        eng.step(); n += 1
    dec = [r for r in rows if not r["is_prefill"]]
    dec = dec[3:]
    return {"tok_s": round(len(dec) * 8 / sum(r["step_ms"] for r in dec) * 1e3, 2),
            "step_ms": round(sum(r["step_ms"] for r in dec) / len(dec), 2),
            "forward_ms": round(sum(r["forward_ms"] for r in dec) / len(dec), 2), "steps": len(dec)}

res = {"cycle": "071007", "case": "decode_b8", "model": "/data/home/lucasbai/models/Qwen3-0.6B",
       "design": "same process, 6 arms in order B A B A B A (both orderings) so a cold-start trend cannot fake the sign",
       "gemm_threads": GEMM_THREADS, "arms": []}
ORDER = [False, True, False, True, True, False]   # B A B A B A: ordering-confounded, so both orders
for i, on in enumerate(ORDER):
    a = arm(on); a["arm"] = "scoped16" if on else "shipped8"; a["pair"] = i
    res["arms"].append(a); print(a)
A = [a for a in res["arms"] if a["arm"] == "scoped16"]
B = [a for a in res["arms"] if a["arm"] == "shipped8"]
ra = sum(a["step_ms"] for a in A) / len(A); rb = sum(b["step_ms"] for b in B) / len(B)
res["ratio_b8"] = round(rb / ra, 4)
res["perf_index_if_only_b8_moves"] = round(res["ratio_b8"] ** (1 / 3), 4)
print("step_ms scoped16", round(ra, 2), "shipped8", round(rb, 2), "ratio", res["ratio_b8"],
      "index", res["perf_index_if_only_b8_moves"])
json.dump(res, open("benchmarks/results/gates/071007/b8_scoped_threads.json", "w"), indent=1)
