import os, sys, time, json, cProfile, pstats, io
import torch
sys.path.insert(0, os.getcwd())
torch.set_num_threads(8)
from mini_vllm import LLM
from mini_vllm.sampling_params import SamplingParams
llm = LLM("/data/home/lucasbai/models/Qwen3-0.6B", enforce_eager=True)
tok = llm.tokenizer("The quick brown fox " * 40)["input_ids"][:128]
llm.generate([tok], SamplingParams(temperature=0.0, max_tokens=4, ignore_eos=True), use_tqdm=False)
pr = cProfile.Profile()
t0 = time.perf_counter()
pr.enable()
llm.generate([tok], SamplingParams(temperature=0.0, max_tokens=16, ignore_eos=True), use_tqdm=False)
pr.disable()
wall = (time.perf_counter() - t0) * 1000
s = io.StringIO()
ps = pstats.Stats(pr, stream=s).sort_stats("tottime")
ps.print_stats(28)
print(json.dumps({"wall_ms": round(wall,1), "loadavg": open("/proc/loadavg").read().split()[:3]}))
print(s.getvalue()[:4000])
