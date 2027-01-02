import os, sys, time, json
import torch
sys.path.insert(0, os.getcwd())
nt = int(sys.argv[1])
torch.set_num_threads(nt)
from mini_vllm import LLM
from mini_vllm.sampling_params import SamplingParams
llm = LLM("/data/home/lucasbai/models/Qwen3-0.6B", enforce_eager=True)
steps = []
llm.trace = lambda info: steps.append(dict(info))
base = llm.tokenizer("The quick brown fox " * 40)["input_ids"][:128]
prompts = [list(base) for _ in range(8)]
llm.generate(prompts, SamplingParams(temperature=0.0, max_tokens=4, ignore_eos=True), use_tqdm=False)
steps.clear()
llm.generate(prompts, SamplingParams(temperature=0.0, max_tokens=16, ignore_eos=True), use_tqdm=False)
dec = sorted(s["step_ms"] for s in steps if not s["is_prefill"])
n = len(dec)
print(json.dumps({"threads": nt, "n": n, "median_step_ms": round(dec[n//2], 1),
                  "min": round(min(dec),1), "max": round(max(dec),1),
                  "b8_tok_s": round(8*(n-1)*1000/sum(dec), 2),
                  "loadavg": open("/proc/loadavg").read().split()[:3]}))
