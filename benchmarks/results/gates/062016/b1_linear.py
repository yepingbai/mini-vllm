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
        a=agg.setdefault(tuple(w.shape),{"ms":0.0,"n":0}); a["ms"]+=dt*1e3; a["n"]+=1
    return r
LL._linear=lin
if hasattr(MR,"_linear"): MR._linear=lin
run=MR.ModelRunner.run
def r(self,seqs,is_prefill):
    state["decode"]= not is_prefill
    return run(self,seqs,is_prefill)
MR.ModelRunner.run=r
rows=[]
MODEL="/data/home/lucasbai/models/Qwen3-0.6B"
g=json.load(open("benchmarks/golden/golden.json"))
tk=g["perf_cases"]["decode_b1"]["prompt_token_ids"]
eng=LLMEngine(MODEL, trace=rows.append, device="cpu", dtype="float32", max_model_len=2048, max_num_seqs=16,
              max_num_batched_tokens=2048, kvcache_block_size=32, num_kvcache_blocks=256,
              enforce_eager=True, enable_prefix_caching=False)
sp=SamplingParams(temperature=0.0,max_tokens=16,ignore_eos=True)
eng.add_request(list(tk), sp)
while not eng.is_finished(): eng.step()
dec=[r for r in rows if not r["is_prefill"]]; n=len(dec)
fwd=sum(r["forward_ms"] for r in dec)/n
step=sum(r["step_ms"] for r in dec)/n
linms=sum(a["ms"] for a in agg.values())/n
by=[]
for k,v in sorted(agg.items(), key=lambda kv:-kv[1]["ms"]):
    numel=k[0]*k[1]; by.append({"shape":list(k),"ms_per_step":round(v["ms"]/n,3),
      "calls_per_step":round(v["n"]/n,2),"mb":round(numel*4/1e6,1),
      "gb_s":round(numel*4*v["n"]/n/ (v["ms"]/n) /1e6/1000,1)})
out={"steps":n,"b1_step_ms":round(step,2),"forward_ms":round(fwd,2),
 "linear_total_ms":round(linms,2),"non_linear_ms":round(fwd-linms,2),
 "non_linear_pct":round((fwd-linms)/fwd*100,1),"by_shape":by}
json.dump(out, open("benchmarks/results/gates/062016/b1_linear.json","w"), indent=1)
print(json.dumps(out, indent=1)[:1800])
