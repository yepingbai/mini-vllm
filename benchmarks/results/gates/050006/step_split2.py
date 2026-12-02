import json, os, sys, time
os.environ["OMP_NUM_THREADS"]="8"; os.environ["MKL_NUM_THREADS"]="8"
sys.path.insert(0, os.getcwd())
import torch
torch.set_num_threads(8); torch.set_num_interop_threads(1); torch.set_grad_enabled(False)
from mini_vllm import LLMEngine, SamplingParams
MODEL="/data/home/lucasbai/models/Qwen3-0.6B"
g=json.load(open("benchmarks/golden/golden.json")); tok=g["perf_cases"]["decode_b1"]["prompt_token_ids"]
kw=json.loads(sys.argv[1])
eng=LLMEngine(MODEL, device="cpu", dtype="float32", max_model_len=2048, max_num_seqs=16,
              max_num_batched_tokens=2048, kvcache_block_size=32, num_kvcache_blocks=256,
              enforce_eager=True, **kw)
r=eng.model_runner; acc={"fwd":[],"step":[]}
o_fwd=r.run_model
def fwd(*a,**k):
    t=time.perf_counter(); out=o_fwd(*a,**k); acc["fwd"].append((time.perf_counter()-t)*1e3); return out
r.run_model=fwd
def drive(reps):
    for _ in range(reps):
        eng.add_request(list(tok), SamplingParams(temperature=0.0,max_tokens=16,ignore_eos=True))
        while not eng.is_finished():
            t=time.perf_counter(); eng.step(); acc["step"].append((time.perf_counter()-t)*1e3)
drive(1)
for k in acc: acc[k].clear()
drive(3)
def med(v):
    v=sorted(v); return round(v[len(v)//2],1) if v else None
print(json.dumps({"cfg":kw,"step_median_ms":med(acc["step"]),"fwd_median_ms":med(acc["fwd"]),
 "decode_tok_s":round((len(acc["step"])-1)*1000/sum(acc["step"]),2),
 "loadavg":open("/proc/loadavg").read().split()[:3]}))
