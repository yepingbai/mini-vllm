import json, os, sys, time
os.environ["OMP_NUM_THREADS"]="8"; os.environ["MKL_NUM_THREADS"]="8"
sys.path.insert(0, os.getcwd())
import torch
torch.set_num_threads(8); torch.set_num_interop_threads(1); torch.set_grad_enabled(False)
import mini_vllm.layers.attention as A
from mini_vllm import LLMEngine, SamplingParams
cnt={"view_ok":0,"view_none":0,"gather":0}
o_view, o_gather = A._cache_view, A._gather_cached
def view(*a, **k):
    r=o_view(*a,**k); cnt["view_ok" if r is not None else "view_none"]+=1; return r
def gather(*a, **k):
    cnt["gather"]+=1; return o_gather(*a,**k)
A._cache_view, A._gather_cached = view, gather
MODEL="/data/home/lucasbai/models/Qwen3-0.6B"
g=json.load(open("benchmarks/golden/golden.json")); tok=g["perf_cases"]["decode_b1"]["prompt_token_ids"]
kw=json.loads(sys.argv[1])
base=dict(max_model_len=2048, max_num_seqs=16, max_num_batched_tokens=2048, kvcache_block_size=32, num_kvcache_blocks=256)
base.update(kw)
eng=LLMEngine(MODEL, device="cpu", dtype="float32", enforce_eager=True, **base)
acc=[]
def drive(reps):
    for _ in range(reps):
        eng.add_request(list(tok), SamplingParams(temperature=0.0,max_tokens=16,ignore_eos=True))
        while not eng.is_finished():
            t=time.perf_counter(); eng.step(); acc.append((time.perf_counter()-t)*1e3)
drive(1); acc.clear()
for k in cnt: cnt[k]=0
drive(3)
acc.sort()
print(json.dumps({"cfg":kw,"step_median_ms":round(acc[len(acc)//2],1),"decode_tok_s":round((len(acc)-1)*1000/sum(acc),2),
 "calls":cnt,"mirror_live":eng.model_runner.kv_mirror is not None,
 "loadavg":open("/proc/loadavg").read().split()[:3]}))

