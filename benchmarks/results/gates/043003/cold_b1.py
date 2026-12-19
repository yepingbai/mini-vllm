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
engine = llm.engine if hasattr(llm, "engine") else None
# exactly the gate's loop shape, no warmup
eng = llm
p = SamplingParams(temperature=0.0, max_tokens=16, ignore_eos=True)
t0 = time.perf_counter()
llm.generate([tok], p, use_tqdm=False)
wall = (time.perf_counter() - t0) * 1e3
dec = [s for s in steps if not s["is_prefill"]]
print(json.dumps({
  "wall_ms": round(wall, 1),
  "steps": [{"step_ms": round(s["step_ms"], 1), "forward_ms": round(s["forward_ms"], 1)} for s in steps],
  "decode_step_ms": [round(s["step_ms"], 1) for s in dec],
  "decode_tok_s_from_intervals": round((len(dec) - 1) * 1000 / (sum(s["step_ms"] for s in dec)), 2) if len(dec) > 1 else None,
}, indent=1))
