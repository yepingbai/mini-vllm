import os, sys, time, json
import torch
sys.path.insert(0, os.getcwd())
torch.set_num_threads(8)
from mini_vllm import LLM
from mini_vllm.sampling_params import SamplingParams
llm = LLM("/data/home/lucasbai/models/Qwen3-0.6B", enforce_eager=True)
steps = []
llm.trace = lambda info: steps.append(dict(info))
tok = llm.tokenizer("The quick brown fox " * 40)["input_ids"][:128]
llm.generate([tok], SamplingParams(temperature=0.0, max_tokens=4, ignore_eos=True), use_tqdm=False)  # warm
steps.clear()
t0 = time.perf_counter()
llm.generate([tok], SamplingParams(temperature=0.0, max_tokens=16, ignore_eos=True), use_tqdm=False)
dec = [s["step_ms"] for s in steps if not s["is_prefill"]]
load = open("/proc/loadavg").read().split()[:3]
print(json.dumps({"tag": sys.argv[1], "n": len(dec), "median_step_ms": round(sorted(dec)[len(dec)//2], 1),
                  "min": round(min(dec), 1), "max": round(max(dec), 1),
                  "decode_tok_s": round((len(dec)-1)*1000/sum(dec), 2), "loadavg": load}))
