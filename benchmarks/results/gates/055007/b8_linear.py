import json, os, sys, time
os.environ["OMP_NUM_THREADS"]="8"; os.environ["MKL_NUM_THREADS"]="8"
sys.path.insert(0, os.getcwd())
import torch
torch.set_num_threads(8); torch.set_num_interop_threads(1); torch.set_grad_enabled(False)
import mini_vllm.layers.linear as LL
import mini_vllm.engine.model_runner as MR
from mini_vllm import LLMEngine, SamplingParams
agg={}; state={"decode":False}
o=LL._linear
def lin(x,w,bias=None,cache=None):
    t=time.perf_counter(); r=o(x,w,bias,cache); dt=time.perf_counter()-t
    if state["decode"]:
        k=f"{tuple(w.shape)}xM{x.size(0)}"
        a=agg.setdefault(k,{"ms":0.0,"n":0}); a["ms"]+=dt*1e3; a["n"]+=1
    return r
LL._linear=lin
# model_runner imported _linear by name; patch there too
if hasattr(MR,"_linear"): MR._linear=lin
run=MR.ModelRunner.run
def r(self,seqs,is_prefill):
    state["decode"]= not is_prefill
    return run(self,seqs,is_prefill)
MR.ModelRunner.run=r
rows=[]
MODEL="/data/home/lucasbai/models/Qwen3-0.6B"
g=json.load(open("benchmarks/golden/golden.json")); tk=g["perf_cases"]["decode_b8"]["prompt_token_ids"]
eng=LLMEngine(MODEL, trace=rows.append, device="cpu", dtype="float32", max_model_len=2048, max_num_seqs=16,
              max_num_batched_tokens=2048, kvcache_block_size=32, num_kvcache_blocks=256,
              enforce_eager=True, enable_prefix_caching=True)
sp=SamplingParams(temperature=0.0,max_tokens=16,ignore_eos=True)
for p in tk: eng.add_request(list(p), sp)
while not eng.is_finished(): eng.step()
dec=[r for r in rows if not r["is_prefill"]]; n=len(dec)
tot=sum(a["ms"] for a in agg.values())/n
items=sorted(agg.items(), key=lambda kv:-kv[1]["ms"])
out={"steps":n,"forward_ms":round(sum(r["forward_ms"] for r in dec)/n,2),
     "linear_total_ms":round(tot,2),"by_shape":[
  {"k":k,"ms_per_step":round(v["ms"]/n,3),"calls_per_step":round(v["n"]/n,2),
   "gb_s":round(v["n"]*eval(k.split("xM")[0].replace("(","").replace(")","").replace(" ","").split(",")[0])*0+0,1)} for k,v in items[:8]]}
print(json.dumps(out, indent=1))
