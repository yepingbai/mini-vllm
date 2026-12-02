import json, os, sys
os.environ["OMP_NUM_THREADS"]="8"; os.environ["MKL_NUM_THREADS"]="8"
sys.path.insert(0, os.getcwd())
import torch
torch.set_num_threads(8); torch.set_num_interop_threads(1); torch.set_grad_enabled(False)
import mini_vllm.layers.attention as A
import mini_vllm.engine.model_runner as MR
from mini_vllm import LLMEngine, SamplingParams
c={"view_ok":0,"view_none":0,"gather":0,"mirror_plan":{}}
ov=A._cache_view
def view(k,v,ids,length):
    r=ov(k,v,ids,length)
    c["view_ok" if r is not None else "view_none"]+=1
    return r
A._cache_view=view
og=A._gather_cached
def g(*a,**k):
    c["gather"]+=1; return og(*a,**k)
A._gather_cached=g
om=MR.ModelRunner.plan_kv_mirror
def pm(self, seqs, is_prefill):
    r=om(self, seqs, is_prefill)
    key=("prefill" if is_prefill else "decode")+("_mirror" if r is not None else "_none")
    c["mirror_plan"][key]=c["mirror_plan"].get(key,0)+1
    return r
MR.ModelRunner.plan_kv_mirror=pm
MODEL="/data/home/lucasbai/models/Qwen3-0.6B"
g_=json.load(open("benchmarks/golden/golden.json")); tok=g_["perf_cases"]["decode_b8"]["prompt_token_ids"]
kw=json.loads(sys.argv[1])
eng=LLMEngine(MODEL, device="cpu", dtype="float32", max_model_len=2048, max_num_seqs=16,
              max_num_batched_tokens=2048, kvcache_block_size=32, num_kvcache_blocks=256,
              enforce_eager=True, **kw)
sp=SamplingParams(temperature=0.0,max_tokens=16,ignore_eos=True)
prompts = tok if isinstance(tok[0], list) else [tok]
for rep in range(1):
    for p in prompts: eng.add_request(list(p), sp)
while not eng.is_finished(): eng.step()
print(json.dumps({"cfg":kw,"counts":c}))
