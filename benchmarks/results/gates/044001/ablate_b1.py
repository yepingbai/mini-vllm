"""In-situ ablation of the batch-1 decode step: which component owns the 50 ms?

Usage: python /tmp/ablate_b1.py <base|head-off|attn-off|both-off>

Each condition replaces one component with a zero tensor of the same shape, so
the rest of the step -- and the surrounding Python -- runs unchanged.  No
profiler is involved: cProfile inflates this harness by 3.5x (see
profiler_invalid.json), so the ablation difference is the only trustworthy
apportionment.
"""
import os, sys, time, json
import torch
sys.path.insert(0, os.getcwd())
torch.set_num_threads(8)
from mini_vllm import LLM
from mini_vllm.sampling_params import SamplingParams

tag = sys.argv[1]
head_off = tag in ("head-off", "both-off")
attn_off = tag in ("attn-off", "both-off")
llm = LLM("/data/home/lucasbai/models/Qwen3-0.6B", enforce_eager=True)
m = llm.model_runner.model
if head_off:
    V = 151936
    m.compute_logits = lambda hidden: torch.zeros((hidden.shape[0], V), dtype=hidden.dtype)
if attn_off:
    orig = torch.nn.functional.scaled_dot_product_attention
    def zero_sdpa(q, k, v, *a, **kw):
        return torch.zeros_like(q)
    torch.nn.functional.scaled_dot_product_attention = zero_sdpa
steps = []
llm.trace = lambda info: steps.append(dict(info))
tok = llm.tokenizer("The quick brown fox " * 40)["input_ids"][:128]
llm.generate([tok], SamplingParams(temperature=0.0, max_tokens=4, ignore_eos=True), use_tqdm=False)
steps.clear()
llm.generate([tok], SamplingParams(temperature=0.0, max_tokens=16, ignore_eos=True), use_tqdm=False)
dec = sorted(s["step_ms"] for s in steps if not s["is_prefill"])
n = len(dec)
print(json.dumps({"tag": tag, "n": n, "median_step_ms": round(dec[n//2], 1),
                  "min": round(min(dec), 1), "max": round(max(dec), 1),
                  "decode_tok_s": round((n-1)*1000/sum(dec), 2) if n > 1 else None,
                  "loadavg": open("/proc/loadavg").read().split()[:3]}))
