import os,sys,time,json,torch
sys.path.insert(0,os.getcwd()); torch.set_num_threads(8)
from mini_vllm import LLM
from mini_vllm.sampling_params import SamplingParams
llm=LLM("/data/home/lucasbai/models/Qwen3-0.6B",enforce_eager=True)
steps=[]; llm.trace=lambda i: steps.append(dict(i))
b=llm.tokenizer("The quick brown fox "*40)["input_ids"][:128]
p=[list(b) for _ in range(8)]
llm.generate(p,SamplingParams(temperature=0.0,max_tokens=4,ignore_eos=True),use_tqdm=False)
steps.clear(); t0=time.perf_counter()
out=llm.generate(p,SamplingParams(temperature=0.0,max_tokens=16,ignore_eos=True),use_tqdm=False)
wall=(time.perf_counter()-t0)*1000
dec=[s["step_ms"] for s in steps if not s["is_prefill"]]
print(json.dumps({"n_steps":len(dec),"wall_ms":round(wall),"median_step_ms":round(sorted(dec)[len(dec)//2],1),
 "sum_step_ms":round(sum(dec)),"n_out":len(out[0].get("token_ids",[])) if out else "?"}))
