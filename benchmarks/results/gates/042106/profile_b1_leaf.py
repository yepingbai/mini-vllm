import os, sys, time, json, statistics as st
import torch
sys.path.insert(0, os.getcwd())
torch.set_num_threads(8)
from mini_vllm import LLM
from mini_vllm.sampling_params import SamplingParams
from mini_vllm.layers import linear as linear_mod

acc = {}
def bump(k, dt):
    a = acc.setdefault(k, [0.0, 0]); a[0] += dt; a[1] += 1
real_linear = linear_mod._linear
def timed_linear(x, weight, bias=None, cache=None):
    t = time.perf_counter()
    out = real_linear(x, weight, bias, cache)
    dt = (time.perf_counter() - t) * 1e3
    n = weight.size(0)
    bump("head" if n >= 100000 else ("linear_" + str(weight.size(1))), dt)
    return out
linear_mod._linear = timed_linear

llm = LLM("/data/home/lucasbai/models/Qwen3-0.6B", enforce_eager=True)
steps = []
llm.trace = lambda info: steps.append(dict(info))
tok = llm.tokenizer("The quick brown fox " * 40)["input_ids"][:128]
prompts = [tok]
llm.generate(prompts, SamplingParams(max_tokens=4, temperature=0.0), use_tqdm=False)  # warm
acc.clear(); steps.clear()
out = llm.generate(prompts, SamplingParams(max_tokens=16, temperature=0.0), use_tqdm=False)
dec = [s for s in steps if not s["is_prefill"]]
n = len(dec)
med = st.median([s["step_ms"] for s in dec])
rows = {k: {"ms_per_step": round(v[0] / n, 2), "calls_per_step": round(v[1] / n, 1)} for k, v in acc.items()}
leaf = sum(v["ms_per_step"] for v in rows.values())
print(json.dumps({"bs": 1, "decode_steps": n, "step_ms_median": round(med, 2),
                  "leaf_linear_ms": round(leaf, 2), "host_and_attn_residual_ms": round(med - leaf, 2),
                  "breakdown": rows, "tok_s": round(1000 / med, 2)}, indent=1))
